from __future__ import annotations

from typing import cast

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.why_moved import router as why_moved_router
from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import Availability
from app.engines.why_moved.schemas import AttributionWindow
from app.engines.why_moved.version import WHY_MOVED_ENGINE_VERSION
from app.models.user import User
from app.models.why_moved import WhyMovedSnapshotRecord
from app.providers.demo import DemoMarketDataProvider
from app.providers.news import UnavailableNewsProvider
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.structure import StructureService
from app.services.why_moved import WhyMovedService
from app.websocket.hub import WebSocketHub


async def _authorized_user() -> User:
    return cast(User, object())


async def test_why_moved_gold_india_stock_database_and_api_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    structure = StructureService(session_factory)
    gold = GoldIntelligenceService(session_factory, structure)
    india = IndiaIntelligenceService(session_factory, structure)
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    market = MarketStreamService(
        provider=DemoMarketDataProvider(),
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
        structure_service=structure,
        gold_service=gold,
        india_service=india,
    )
    await market.initialize()
    await news.initialize()
    service = WhyMovedService(session_factory, structure, gold, india, news)
    await service.initialize()

    gold_result = await service.analyze("XAUUSD", AttributionWindow.H1)
    nifty_result = await service.analyze("NIFTY", AttributionWindow.TODAY)
    stock_result = await service.analyze("RELIANCE", AttributionWindow.M15)

    assert gold_result.engine_version == WHY_MOVED_ENGINE_VERSION
    assert gold_result.availability is Availability.PARTIAL
    assert gold_result.primary_driver is None
    assert gold_result.price_move.candle_count >= 1
    assert any(item.capability == "COMEX_FUTURES_FLOW" for item in gold_result.capabilities)
    assert all(
        gold_result.window_start <= item.occurred_at <= gold_result.as_of
        for item in gold_result.timeline
    )
    assert any(item.capability == "MARKET_BREADTH" for item in nifty_result.capabilities)
    assert any(item.capability == "RELATIVE_STRENGTH" for item in stock_result.capabilities)
    assert "does not prove a single cause" in stock_result.disclaimer
    assert len(service.catalog().instruments) == 15

    async with session_factory() as session:
        snapshot_count = await session.scalar(
            select(func.count()).select_from(WhyMovedSnapshotRecord)
        )
    assert snapshot_count == 3

    app = FastAPI()
    app.include_router(why_moved_router, prefix="/api/v1")
    app.state.why_moved_service = service
    app.dependency_overrides[get_current_user] = _authorized_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        catalog = await client.get("/api/v1/why-moved")
        attribution = await client.get("/api/v1/why-moved/XAUUSD", params={"window": "1h"})
        unsupported = await client.get("/api/v1/why-moved/NIFTYIT")
        invalid_window = await client.get(
            "/api/v1/why-moved/XAUUSD", params={"window": "YESTERDAY"}
        )

    assert catalog.status_code == 200
    assert len(catalog.json()["instruments"]) == 15
    assert attribution.status_code == 200
    assert attribution.json()["symbol"] == "XAUUSD"
    assert unsupported.status_code == 404
    assert invalid_window.status_code == 422
