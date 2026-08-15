from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket

from app.schemas.market_data import MarketEvent


@dataclass(eq=False, slots=True)
class ClientConnection:
    socket: WebSocket
    symbols: set[str] = field(default_factory=set)
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __hash__(self) -> int:
        return id(self)


class WebSocketHub:
    def __init__(self) -> None:
        self._connections: set[ClientConnection] = set()
        self._lock = asyncio.Lock()
        self._sequence = 0

    async def connect(self, socket: WebSocket, symbols: set[str]) -> ClientConnection:
        await socket.accept()
        connection = ClientConnection(socket=socket, symbols=symbols)
        async with self._lock:
            self._connections.add(connection)
        return connection

    async def disconnect(self, connection: ClientConnection) -> None:
        async with self._lock:
            self._connections.discard(connection)

    async def broadcast(self, event: MarketEvent) -> None:
        async with self._lock:
            targets = [
                connection
                for connection in self._connections
                if event.instrument in connection.symbols or "*" in connection.symbols
            ]
        if not targets:
            return
        results = await asyncio.gather(
            *(self._safe_send(connection, event) for connection in targets),
            return_exceptions=True,
        )
        for connection, result in zip(targets, results, strict=True):
            if isinstance(result, Exception):
                await self.disconnect(connection)

    async def publish(
        self, event_type: str, instrument: str, payload: dict[str, Any]
    ) -> MarketEvent:
        async with self._lock:
            self._sequence += 1
            sequence = self._sequence
        event = MarketEvent(
            type=event_type,
            instrument=instrument,
            sequence=sequence,
            emitted_at=datetime.now(UTC),
            payload=payload,
        )
        await self.broadcast(event)
        return event

    @staticmethod
    async def _safe_send(connection: ClientConnection, event: MarketEvent) -> None:
        async with connection.send_lock:
            await connection.socket.send_json(event.model_dump(mode="json"))

    @property
    def connection_count(self) -> int:
        return len(self._connections)
