from __future__ import annotations

from typing import cast

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.setups import router as setup_router
from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import Availability
from app.engines.setups.profiles import build_profiles
from app.engines.setups.schemas import SetupMarket
from app.engines.setups.version import SETUP_SCANNER_ENGINE_VERSION
from app.models.setup import SetupCandidateRecord, SetupSnapshotRecord
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.providers.news import UnavailableNewsProvider
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.websocket.hub import WebSocketHub


async def _authorized_user() -> User:
    return cast(User, object())


async def test_setup_scanner_database_api_and_ranking_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    structure = StructureService(session_factory)
    gold = GoldIntelligenceService(session_factory, structure)
    india = IndiaIntelligenceService(session_factory, structure)
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    scanner = SetupScannerService(
        session_factory,
        structure,
        gold,
        india,
        news,
        build_profiles(
            gold_weights={
                "structure": 20,
                "liquidity": 15,
                "flow": 15,
                "macro": 15,
                "breakout_quality": 10,
                "session_context": 10,
                "news_events": 10,
                "location": 5,
            },
            india_weights={
                "structure": 20,
                "volume": 15,
                "liquidity": 10,
                "relative_strength": 15,
                "sector": 10,
                "market_breadth": 10,
                "news": 10,
                "location_risk": 10,
            },
            ready_threshold=80,
            forming_threshold=65,
            minimum_completeness=60,
            gold_horizon_minutes=360,
            india_horizon_minutes=1440,
        ),
    )
    market = MarketStreamService(
        provider=provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
        structure_service=structure,
        gold_service=gold,
        india_service=india,
        setup_scanner_service=scanner,
    )
    await market.initialize()
    await news.initialize()
    await scanner.initialize()

    feed = scanner.feed()
    summary = scanner.summary()
    assert feed.engine_version == SETUP_SCANNER_ENGINE_VERSION
    assert feed.availability is Availability.PARTIAL
    assert feed.scanned_instruments == 13
    assert feed.total == 13
    assert [item.rank for item in feed.candidates] == list(range(1, 14))
    assert {item.market for item in feed.candidates} == {
        SetupMarket.GOLD,
        SetupMarket.INDIA,
    }
    assert all(item.action_label is None for item in feed.candidates)
    assert all(
        sum(component.weight for component in item.components) == 100 for item in feed.candidates
    )
    assert any(item.evidence_completeness < 100 for item in feed.candidates)
    assert summary.ready + summary.forming + summary.wait == 13
    assert summary.invalidated == 0
    assert summary.expired == 0

    async with session_factory() as session:
        candidate_count = await session.scalar(
            select(func.count()).select_from(SetupCandidateRecord)
        )
        snapshot_count = await session.scalar(select(func.count()).select_from(SetupSnapshotRecord))
    assert candidate_count == 13
    assert snapshot_count == 13

    app = FastAPI()
    app.include_router(setup_router, prefix="/api/v1")
    app.state.setup_scanner_service = scanner
    app.dependency_overrides[get_current_user] = _authorized_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        responses = {
            "feed": await client.get("/api/v1/setups"),
            "gold": await client.get("/api/v1/setups", params={"market": "GOLD"}),
            "wait": await client.get("/api/v1/setups", params={"statuses": "WAIT"}),
            "summary": await client.get("/api/v1/setups/summary"),
            "candidate": await client.get("/api/v1/setups/RELIANCE"),
            "history": await client.get("/api/v1/setups/RELIANCE/history"),
        }
        bad_status = await client.get("/api/v1/setups", params={"statuses": "CERTAIN"})
        missing = await client.get("/api/v1/setups/NOT_A_SYMBOL")

    assert all(response.status_code == 200 for response in responses.values())
    assert responses["feed"].json()["scanned_instruments"] == 13
    assert responses["gold"].json()["total"] == 1
    assert responses["candidate"].json()["symbol"] == "RELIANCE"
    assert responses["candidate"].json()["action_label"] is None
    assert responses["history"].json()["snapshots"]
    assert bad_status.status_code == 422
    assert missing.status_code == 404
