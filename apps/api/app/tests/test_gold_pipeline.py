from __future__ import annotations

from typing import Any, cast

from fastapi import FastAPI, WebSocket
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.gold import router as gold_router
from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import AIStatus, Availability, GenerationMode
from app.engines.gold.version import GOLD_INTELLIGENCE_ENGINE_VERSION
from app.models.gold import GoldMarketStateRecord, GoldSessionSnapshotRecord
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import Timeframe
from app.services.gold import GoldIntelligenceService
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


async def test_gold_database_api_analysis_and_transport_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    structure = StructureService(session_factory)
    gold = GoldIntelligenceService(session_factory, structure)
    hub = WebSocketHub()
    market = MarketStreamService(
        provider=provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=hub,
        max_candle_limit=1000,
        structure_service=structure,
        gold_service=gold,
    )
    await market.initialize()

    initial = gold.state()
    assert initial.engine_version == GOLD_INTELLIGENCE_ENGINE_VERSION
    assert initial.comex_exchange_liquidity.availability is Availability.UNAVAILABLE
    assert initial.macro.availability is Availability.UNAVAILABLE
    assert initial.economic_events.availability is Availability.UNAVAILABLE

    socket = FakeSocket()
    connection = await hub.connect(cast(WebSocket, socket), {"XAUUSD"})
    quote = await provider.get_quote("XAUUSD")
    next_candle = (await provider.get_candles("XAUUSD", Timeframe.M5, 1))[0]
    await market.ingest_observation(quote, next_candle)
    update_types = {message["type"] for message in socket.messages}
    assert {"gold.state.update", "gold.session.update", "gold.event_mode.update"} <= update_types
    await hub.disconnect(connection)

    state = gold.state()
    assert state.available
    assert state.quote is not None
    assert len(state.sessions.sessions) == 3
    analysis = gold.analysis()
    assert analysis.generation_mode is GenerationMode.DETERMINISTIC
    assert analysis.ai_status is AIStatus.UNAVAILABLE
    assert analysis.counter_evidence
    assert analysis.data_limitations

    async with session_factory() as session:
        state_count = await session.scalar(select(func.count()).select_from(GoldMarketStateRecord))
        session_count = await session.scalar(
            select(func.count()).select_from(GoldSessionSnapshotRecord)
        )
    assert state_count == 1
    assert session_count == 3

    app = FastAPI()
    app.include_router(gold_router, prefix="/api/v1")
    app.state.gold_intelligence_service = gold
    app.dependency_overrides[get_current_user] = _authorized_user
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = {
            path: await client.get(f"/api/v1/gold/{path}")
            for path in ("state", "sessions", "macro", "events", "analysis")
        }

    assert all(response.status_code == 200 for response in responses.values())
    assert responses["state"].json()["engine_version"] == GOLD_INTELLIGENCE_ENGINE_VERSION
    assert responses["analysis"].json()["ai_status"] == AIStatus.UNAVAILABLE.value
    assert responses["analysis"].json()["generation_mode"] == GenerationMode.DETERMINISTIC.value
