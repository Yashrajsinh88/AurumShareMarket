from __future__ import annotations

import asyncio
import time

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.observability.metrics import MetricsRegistry
from app.observability.version import PRODUCTION_HARDENING_VERSION
from app.schemas.operations import ComponentHealth, RuntimeHealth
from app.services.market_stream import MarketStreamService
from app.services.rate_limit import RateLimiter
from app.websocket.hub import WebSocketHub


class RuntimeHealthMonitor:
    """Coalesce dependency probes so health polling cannot overload the database."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        redis: Redis | None,
        stream: MarketStreamService,
        hub: WebSocketHub,
        limiter: RateLimiter,
        metrics: MetricsRegistry,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._redis = redis
        self._stream = stream
        self._hub = hub
        self._limiter = limiter
        self._metrics = metrics
        self._settings = settings
        self._lock = asyncio.Lock()
        self._cached: RuntimeHealth | None = None
        self._expires_at = 0.0

    async def snapshot(self) -> RuntimeHealth:
        now = time.monotonic()
        if self._cached is not None and now < self._expires_at:
            return self._cached
        async with self._lock:
            now = time.monotonic()
            if self._cached is not None and now < self._expires_at:
                return self._cached
            self._cached = await runtime_health(
                session_factory=self._session_factory,
                redis=self._redis,
                stream=self._stream,
                hub=self._hub,
                limiter=self._limiter,
                metrics=self._metrics,
                settings=self._settings,
            )
            self._expires_at = time.monotonic() + self._settings.readiness_cache_seconds
            return self._cached


async def runtime_health(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    redis: Redis | None,
    stream: MarketStreamService,
    hub: WebSocketHub,
    limiter: RateLimiter,
    metrics: MetricsRegistry,
    settings: Settings,
) -> RuntimeHealth:
    components: list[ComponentHealth] = []

    database_started = time.perf_counter()
    try:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
        components.append(
            ComponentHealth(
                name="database",
                status="OPERATIONAL",
                required=True,
                latency_ms=round((time.perf_counter() - database_started) * 1000, 2),
            )
        )
    except Exception as exc:
        components.append(
            ComponentHealth(
                name="database",
                status="UNAVAILABLE",
                required=True,
                latency_ms=round((time.perf_counter() - database_started) * 1000, 2),
                detail=type(exc).__name__,
            )
        )

    redis_started = time.perf_counter()
    if redis is None:
        components.append(
            ComponentHealth(
                name="redis",
                status="UNAVAILABLE" if settings.readiness_require_redis else "DEGRADED",
                required=settings.readiness_require_redis,
                detail="Distributed cache and rate limiting are unavailable; local limits apply.",
            )
        )
    else:
        try:
            await redis.ping()
            components.append(
                ComponentHealth(
                    name="redis",
                    status="OPERATIONAL",
                    required=settings.readiness_require_redis,
                    latency_ms=round((time.perf_counter() - redis_started) * 1000, 2),
                )
            )
        except Exception as exc:
            components.append(
                ComponentHealth(
                    name="redis",
                    status="UNAVAILABLE" if settings.readiness_require_redis else "DEGRADED",
                    required=settings.readiness_require_redis,
                    latency_ms=round((time.perf_counter() - redis_started) * 1000, 2),
                    detail=type(exc).__name__,
                )
            )

    components.append(
        ComponentHealth(
            name="market_stream",
            status="OPERATIONAL" if stream.is_running else "UNAVAILABLE",
            required=True,
            detail=stream.last_stream_error,
        )
    )
    required_failure = any(
        component.required and component.status == "UNAVAILABLE" for component in components
    )
    degraded = any(component.status != "OPERATIONAL" for component in components)
    status = "NOT_READY" if required_failure else "DEGRADED" if degraded else "READY"
    provider_state = stream.provider_state
    failover_count = provider_state.get("failover_count", 0)
    metrics.set_gauge("aurum_websocket_connections", hub.connection_count)
    metrics.set_gauge("aurum_market_stream_running", int(stream.is_running))
    return RuntimeHealth(
        status=status,
        version=PRODUCTION_HARDENING_VERSION,
        data_mode=settings.data_mode,
        uptime_seconds=round(metrics.uptime_seconds, 3),
        rate_limit_backend=limiter.backend,
        websocket_connections=hub.connection_count,
        market_stream_running=stream.is_running,
        stream_reconnect_count=stream.reconnect_count,
        active_provider=str(provider_state["active_provider"]),
        provider_failover_count=failover_count if isinstance(failover_count, int) else 0,
        components=components,
    )
