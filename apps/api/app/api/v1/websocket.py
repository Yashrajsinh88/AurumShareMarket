from __future__ import annotations

import asyncio
import json

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import SessionFactory
from app.models.user import User
from app.services.market_stream import MarketStreamService
from app.websocket.hub import WebSocketHub

router = APIRouter()


@router.websocket("/ws/v1/markets")
async def market_socket(websocket: WebSocket) -> None:
    settings = get_settings()
    client_ip = websocket.client.host[:64] if websocket.client else "unknown"
    rate_result = await websocket.app.state.rate_limiter.check(
        f"websocket:{client_ip}",
        settings.websocket_connection_rate_limit,
        settings.websocket_connection_rate_window_seconds,
    )
    if not rate_result.allowed:
        websocket.app.state.metrics.record_rate_limit_rejection("websocket")
        await websocket.close(code=4429, reason="connection rate exceeded")
        return
    token = websocket.cookies.get("aurum_access")
    if not token:
        await websocket.close(code=4401, reason="authentication required")
        return
    try:
        claims = decode_access_token(token, settings)
    except jwt.PyJWTError:
        await websocket.close(code=4401, reason="session expired")
        return
    async with SessionFactory() as session:
        user = await session.get(User, claims.user_id)
        if user is None or not user.is_active:
            await websocket.close(code=4401, reason="account unavailable")
            return

    service: MarketStreamService = websocket.app.state.market_stream
    hub: WebSocketHub = websocket.app.state.websocket_hub
    requested = {
        symbol.strip().upper()
        for symbol in websocket.query_params.get("symbols", "XAUUSD").split(",")
        if symbol.strip()
    }
    if len(requested) > settings.websocket_max_subscriptions:
        websocket.app.state.metrics.record_websocket_rejection("subscriptions")
        await websocket.close(code=4400, reason="too many subscriptions")
        return
    symbols = {"*"} if "*" in requested else requested.intersection(service.symbols)
    if not symbols:
        await websocket.close(code=4404, reason="no supported instruments requested")
        return
    connection = await hub.connect(websocket, symbols)
    await websocket.send_json(
        {
            "type": "connection.ready",
            "instrument": "SYSTEM",
            "sequence": 0,
            "payload": {"symbols": sorted(symbols), "data_mode": settings.data_mode},
        }
    )
    try:
        while True:
            raw_message = await asyncio.wait_for(
                websocket.receive_text(), timeout=settings.websocket_idle_timeout_seconds
            )
            if len(raw_message.encode("utf-8")) > settings.websocket_max_message_bytes:
                websocket.app.state.metrics.record_websocket_rejection("frame_size")
                await websocket.close(code=4400, reason="message too large")
                return
            try:
                message = json.loads(raw_message)
            except json.JSONDecodeError:
                websocket.app.state.metrics.record_websocket_rejection("malformed_json")
                await websocket.close(code=4400, reason="malformed message")
                return
            if not isinstance(message, dict):
                websocket.app.state.metrics.record_websocket_rejection("invalid_shape")
                await websocket.close(code=4400, reason="invalid message")
                return
            message_type = message.get("type")
            if message_type == "ping":
                await websocket.send_json({"type": "pong", "sequence": message.get("sequence", 0)})
            elif message_type == "subscribe":
                symbol = str(message.get("instrument", "")).upper()
                if (
                    symbol in service.symbols
                    and len(connection.symbols) < settings.websocket_max_subscriptions
                ):
                    connection.symbols.add(symbol)
            elif message_type == "unsubscribe":
                connection.symbols.discard(str(message.get("instrument", "")).upper())
    except TimeoutError:
        websocket.app.state.metrics.record_websocket_rejection("idle_timeout")
        await websocket.close(code=4408, reason="heartbeat timeout")
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect(connection)
