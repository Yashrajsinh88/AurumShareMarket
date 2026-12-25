from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.engines.data_quality import DataQualityEngine
from app.engines.setups.profiles import build_profiles
from app.engines.why_moved.schemas import AttributionWindow
from app.providers.demo import DemoMarketDataProvider
from app.providers.factory import build_market_data_provider
from app.providers.news import UnavailableNewsProvider
from app.schemas.common import DataMode, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.instruments import DEFAULT_INSTRUMENTS
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.services.why_moved import WhyMovedService
from app.websocket.hub import WebSocketHub


def test_upstox_only_configuration_has_no_gold_dependency() -> None:
    mapping = {
        str(i["symbol"]): "test|" + str(i["symbol"])
        for i in DEFAULT_INSTRUMENTS
        if i["market"] == "INDIA" and i["symbol"] != "TATAMOTORS"
    }
    settings = Settings(
        _env_file=None,
        data_mode="live",
        live_provider_enabled=True,
        live_provider_name="upstox",
        upstox_access_token=SecretStr("test"),
        upstox_symbol_map=mapping,
        live_disabled_symbols={"TATAMOTORS"},
    )
    provider = build_market_data_provider(settings)
    assert provider.descriptor.name == "upstox"
    assert provider.supports("NIFTY")
    assert not provider.supports("XAUUSD")
    assert not provider.supports("TATAMOTORS")
    with pytest.raises(RuntimeError, match="non-benchmark"):
        build_market_data_provider(settings.model_copy(update={"live_disabled_symbols": {"NIFTY"}}))


class IndiaFixtureProvider(DemoMarketDataProvider):
    """Small deterministic fixtures for integration tests only, never a runtime feed."""

    descriptor = replace(DemoMarketDataProvider.descriptor, name="fixture", is_demo=False)

    def supports(self, symbol: str) -> bool:
        return symbol in {"NIFTY", "BANKNIFTY", "RELIANCE"}

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        assert self.supports(symbol)
        candles = await super().get_candles(symbol, timeframe, 8)
        return [
            c.model_copy(
                update={"data_mode": DataMode.LIVE, "source": "fixture", "volume": Decimal(0)}
            )
            for c in candles
        ]


async def test_india_bootstrap_and_scanner_work_without_gold(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    structure = StructureService(session_factory)
    gold = GoldIntelligenceService(session_factory, structure, enabled=False)
    india = IndiaIntelligenceService(session_factory, structure)
    stream = MarketStreamService(
        IndiaFixtureProvider(),
        session_factory,
        None,
        DataQualityEngine(0.2),
        WebSocketHub(),
        1000,
        structure_service=structure,
        gold_service=gold,
        india_service=india,
    )
    await stream.initialize()
    assert stream.symbols == {"NIFTY", "BANKNIFTY", "RELIANCE"}
    assert not gold.initialized
    with pytest.raises(KeyError):
        gold.state()
    with pytest.raises(RuntimeError, match="not configured"):
        await stream.current_quote("XAUUSD")
    assert india.state().indices.nifty.available
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    await news.initialize()
    settings = Settings(_env_file=None)
    profiles = build_profiles(
        gold_weights=settings.setup_gold_weights,
        india_weights=settings.setup_india_weights,
        ready_threshold=settings.setup_ready_threshold,
        forming_threshold=settings.setup_forming_threshold,
        minimum_completeness=settings.setup_minimum_completeness,
        gold_horizon_minutes=settings.setup_gold_horizon_minutes,
        india_horizon_minutes=settings.setup_india_horizon_minutes,
    )
    scanner = SetupScannerService(session_factory, structure, gold, india, news, profiles)
    await scanner.initialize()
    assert scanner.summary().gold_candidates == 0
    assert scanner.summary().india_candidates > 0

    attribution = WhyMovedService(session_factory, structure, gold, india, news)
    await attribution.initialize()
    result = await attribution.analyze("NIFTY", AttributionWindow.M15)
    assert result.price_move.volume_ratio is None
    assert result.price_move.candle_count > 0
