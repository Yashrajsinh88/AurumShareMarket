from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.data_quality import DataQualityEngine
from app.models.market_data import Candle, Quote
from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import Timeframe
from app.services.instruments import DEFAULT_INSTRUMENTS
from app.services.market_stream import MarketStreamService
from app.websocket.hub import WebSocketHub


async def test_provider_quality_database_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    service = MarketStreamService(
        provider=provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
    )
    await service.initialize()
    quote = await provider.get_quote("XAUUSD")
    candle = (await provider.get_candles("XAUUSD", Timeframe.M5, 1))[0]
    await service.ingest_observation(quote, candle)

    async with session_factory() as session:
        quote_count = await session.scalar(select(func.count()).select_from(Quote))
        candle_count = await session.scalar(select(func.count()).select_from(Candle))
        assert quote_count == 1
        assert candle_count == len(DEFAULT_INSTRUMENTS) * len(Timeframe) * 240 + 1

    stored = await service.current_quote("XAUUSD")
    assert stored.source == "demo_replay"
    assert stored.value == quote.value
