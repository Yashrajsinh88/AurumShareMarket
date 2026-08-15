from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi import WebSocket

from app.schemas.market_data import MarketEvent
from app.websocket.hub import WebSocketHub


class FakeSocket:
    def __init__(self) -> None:
        self.accepted = False
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict[str, Any]) -> None:
        self.messages.append(data)


@pytest.mark.asyncio
async def test_hub_subscriptions_and_reconnect_cleanup() -> None:
    hub = WebSocketHub()
    first = FakeSocket()
    second = FakeSocket()
    first_connection = await hub.connect(cast(WebSocket, first), {"XAUUSD"})
    second_connection = await hub.connect(cast(WebSocket, second), {"NIFTY"})
    event = MarketEvent(
        type="quote.update",
        instrument="XAUUSD",
        sequence=1,
        emitted_at=datetime.now(UTC),
        payload={"value": "100"},
    )
    await hub.broadcast(event)
    assert len(first.messages) == 1
    assert second.messages == []
    await hub.disconnect(first_connection)
    await hub.disconnect(second_connection)
    assert hub.connection_count == 0
