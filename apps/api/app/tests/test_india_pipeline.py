from __future__ import annotations

from typing import Any, cast

from fastapi import FastAPI, WebSocket
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.india import router as india_router
from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import Availability
from app.engines.india.version import INDIA_INTELLIGENCE_ENGINE_VERSION
from app.models.india import (
    IndiaBreadthSnapshotRecord,
    IndiaMarketStateRecord,
    RelativeStrengthSnapshotRecord,
    SectorRotationSnapshotRecord,
)
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import Timeframe
from app.services.india import IndiaIntelligenceService
from app.services.market_stream import MarketStreamService
from app.services.structure import StructureService
from app.websocket.hub import WebSocketHub


async def _authorized_user() -> User:
    return cast(User, object())


class FakeSocket:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        pass

    async def send_json(self, data: dict[str, Any]) -> None:
        self.messages.append(data)


async def test_india_database_api_and_transport_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    structure = StructureService(session_factory)
    india = IndiaIntelligenceService(session_factory, structure)
    hub = WebSocketHub()
    market = MarketStreamService(
        provider=provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=hub,
        max_candle_limit=1000,
        structure_service=structure,
        india_service=india,
    )
    await market.initialize()

    initial = india.state()
    assert initial.engine_version == INDIA_INTELLIGENCE_ENGINE_VERSION
    assert initial.available
    assert initial.indices.nifty.available
    assert initial.indices.banknifty.available
    assert initial.universe.expected_count == 12
    assert initial.universe.available_count == 12
    assert initial.breadth.availability is Availability.AVAILABLE
    assert initial.breadth.coverage_percent == 100
    assert initial.sector_rotation.ranked_sectors == 5
    assert len(initial.relative_strength) == 12
    assert initial.corporate_events.availability is Availability.UNAVAILABLE
    assert initial.fii_dii.availability is Availability.UNAVAILABLE

    socket = FakeSocket()
    connection = await hub.connect(cast(WebSocket, socket), {"NIFTY"})
    quote = await provider.get_quote("NIFTY")
    next_candle = (await provider.get_candles("NIFTY", Timeframe.M5, 1))[0]
    await market.ingest_observation(quote, next_candle)
    update_types = {message["type"] for message in socket.messages}
    assert {
        "india.state.update",
        "india.breadth.update",
        "india.sector_rotation.update",
    } <= update_types
    await hub.disconnect(connection)

    async with session_factory() as session:
        market_count = await session.scalar(
            select(func.count()).select_from(IndiaMarketStateRecord)
        )
        breadth_count = await session.scalar(
            select(func.count()).select_from(IndiaBreadthSnapshotRecord)
        )
        rotation_count = await session.scalar(
            select(func.count()).select_from(SectorRotationSnapshotRecord)
        )
        relative_count = await session.scalar(
            select(func.count()).select_from(RelativeStrengthSnapshotRecord)
        )
    assert market_count == 1
    assert breadth_count == 1
    assert rotation_count == 1
    assert relative_count == 12

    app = FastAPI()
    app.include_router(india_router, prefix="/api/v1")
    app.state.india_intelligence_service = india
    app.dependency_overrides[get_current_user] = _authorized_user
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = {
            path: await client.get(f"/api/v1/india/{path}")
            for path in (
                "state",
                "indices",
                "universe",
                "breadth",
                "sectors",
                "corporate-events",
                "relative-strength/RELIANCE",
            )
        }
        missing = await client.get("/api/v1/india/relative-strength/NOT-A-SYMBOL")

    assert all(response.status_code == 200 for response in responses.values())
    assert responses["state"].json()["engine_version"] == INDIA_INTELLIGENCE_ENGINE_VERSION
    assert responses["breadth"].json()["coverage_percent"] == "100.00"
    assert responses["corporate-events"].json()["availability"] == "UNAVAILABLE"
    assert missing.status_code == 404
