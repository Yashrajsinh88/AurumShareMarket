from __future__ import annotations

from typing import Any, cast

from fastapi import FastAPI, WebSocket
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.structure import router as structure_router
from app.engines.data_quality import DataQualityEngine
from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.models.structure import (
    MarketStateSnapshotRecord,
    MarketStructureStateRecord,
    SwingPointRecord,
)
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.schemas.common import Timeframe
from app.services.instruments import STRUCTURE_ENABLED_SYMBOLS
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


async def test_candles_engine_database_api_and_transport_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    provider = DemoMarketDataProvider()
    structure = StructureService(session_factory)
    hub = WebSocketHub()
    market = MarketStreamService(
        provider=provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=hub,
        max_candle_limit=1000,
        structure_service=structure,
    )
    await market.initialize()

    snapshot = structure.snapshot("XAUUSD", Timeframe.M15)
    multi = structure.multi_timeframe("XAUUSD")
    assert snapshot.engine_version == MARKET_STRUCTURE_ENGINE_VERSION
    assert snapshot.swings
    assert set(multi.structure) == set(Timeframe)

    async with session_factory() as session:
        swing_count = await session.scalar(select(func.count()).select_from(SwingPointRecord))
        state_count = await session.scalar(
            select(func.count()).select_from(MarketStructureStateRecord)
        )
        snapshot_count = await session.scalar(
            select(func.count()).select_from(MarketStateSnapshotRecord)
        )
    assert (swing_count or 0) > 0
    assert state_count == len(STRUCTURE_ENABLED_SYMBOLS) * len(Timeframe)
    assert snapshot_count == len(STRUCTURE_ENABLED_SYMBOLS) * len(Timeframe)

    socket = FakeSocket()
    connection = await hub.connect(cast(WebSocket, socket), {"XAUUSD"})
    quote = await provider.get_quote("XAUUSD")
    next_candle = (await provider.get_candles("XAUUSD", Timeframe.M5, 1))[0]
    await market.ingest_observation(quote, next_candle)
    update_types = {message["type"] for message in socket.messages}
    assert {
        "quote.update",
        "candle.update",
        "structure.update",
        "market_state.update",
    } <= update_types
    structure_payload = next(
        message["payload"] for message in socket.messages if message["type"] == "structure.update"
    )
    assert structure_payload["engine_version"] == MARKET_STRUCTURE_ENGINE_VERSION
    assert structure_payload["timeframe"] == Timeframe.M5.value
    assert structure_payload["freshness"] == "HISTORICAL"
    await hub.disconnect(connection)

    app = FastAPI()
    app.include_router(structure_router, prefix="/api/v1")
    app.state.structure_service = structure
    app.dependency_overrides[get_current_user] = _authorized_user
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        structure_response = await client.get(
            "/api/v1/structure/XAUUSD", params={"timeframe": "15m"}
        )
        multi_response = await client.get("/api/v1/structure/XAUUSD/multi-timeframe")
        liquidity_response = await client.get(
            "/api/v1/liquidity/XAUUSD", params={"timeframe": "15m"}
        )
        breakout_response = await client.get(
            "/api/v1/breakouts/XAUUSD", params={"timeframe": "15m"}
        )
        regime_response = await client.get("/api/v1/regime/XAUUSD", params={"timeframe": "15m"})
    assert structure_response.status_code == 200
    assert structure_response.json()["engine_version"] == MARKET_STRUCTURE_ENGINE_VERSION
    assert multi_response.status_code == 200
    assert len(multi_response.json()["structure"]) == len(Timeframe)
    assert liquidity_response.status_code == 200
    assert isinstance(liquidity_response.json(), list)
    assert breakout_response.status_code == 200
    assert isinstance(breakout_response.json(), list)
    assert regime_response.status_code == 200
    assert regime_response.json()["engine_version"] == MARKET_STRUCTURE_ENGINE_VERSION
