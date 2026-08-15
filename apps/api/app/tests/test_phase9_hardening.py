from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import ClassVar, cast

import httpx
import pytest
from fastapi import FastAPI, Request
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.provider import AIProviderDescriptor, FailoverAIProvider
from app.ai.schemas import AIChatResponse, AIProviderSynthesis, AIToolResult
from app.core.config import Settings
from app.core.middleware import (
    APIGuardMiddleware,
    RequestBodyLimitMiddleware,
    RequestContextMiddleware,
)
from app.observability.metrics import MetricsRegistry
from app.providers.base import (
    MarketDataProvider,
    ProviderCapability,
    ProviderDescriptor,
    ProviderResult,
)
from app.providers.demo import DemoMarketDataProvider
from app.providers.resilient import ResilientMarketDataProvider
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote
from app.services.audit import identity_fingerprint, sanitized_audit_payload
from app.services.market_stream import MarketStreamService
from app.services.operations import runtime_health
from app.services.rate_limit import RateLimiter
from app.websocket.hub import WebSocketHub


class FailingProvider(MarketDataProvider):
    def __init__(self, name: str, *, is_demo: bool) -> None:
        self.descriptor = ProviderDescriptor(
            name=name,
            display_name=name,
            capabilities=frozenset({ProviderCapability.QUOTES, ProviderCapability.CANDLES}),
            is_demo=is_demo,
        )

    async def get_quote(self, symbol: str) -> NormalizedQuote:
        del symbol
        raise ConnectionError("provider transport unavailable")

    async def get_candles(
        self, symbol: str, timeframe: Timeframe, limit: int
    ) -> list[NormalizedCandle]:
        del symbol, timeframe, limit
        raise ConnectionError("provider transport unavailable")

    async def get_trades(self, symbol: str, limit: int) -> ProviderResult:
        del symbol, limit
        raise ConnectionError("provider transport unavailable")

    async def get_market_depth(self, symbol: str) -> ProviderResult:
        del symbol
        raise ConnectionError("provider transport unavailable")

    async def get_open_interest(self, symbol: str) -> ProviderResult:
        del symbol
        raise ConnectionError("provider transport unavailable")

    async def resume_from(self, latest_candles: Mapping[str, datetime]) -> None:
        del latest_candles
        raise ConnectionError("provider transport unavailable")

    async def stream_symbols(
        self, symbols: list[str]
    ) -> AsyncIterator[tuple[NormalizedQuote, NormalizedCandle]]:
        del symbols
        if False:  # pragma: no cover - async generator shape
            yield cast(tuple[NormalizedQuote, NormalizedCandle], ())
        raise ConnectionError("provider transport unavailable")


class StubAIProvider:
    def __init__(self, name: str, *, fail: bool) -> None:
        self.descriptor = AIProviderDescriptor(name=name, model="test-model", available=True)
        self._fail = fail

    async def synthesize(
        self,
        *,
        question: str,
        draft: AIChatResponse,
        evidence: list[AIToolResult],
    ) -> AIProviderSynthesis:
        del question, draft, evidence
        if self._fail:
            raise ConnectionError("gateway unavailable")
        return AIProviderSynthesis(
            market_state="NEUTRAL",
            action="WAIT",
            evidence_quality="LOW",
            summary="Evidence remains limited.",
            sections=[],
        )


class FakeRuntimeStream:
    is_running = True
    reconnect_count = 2
    last_stream_error = None
    provider_state: ClassVar[dict[str, object]] = {
        "active_provider": "demo_replay",
        "failover_count": 1,
        "providers": [],
    }


def production_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "production",
        "jwt_secret": SecretStr("ProdJwt_2026_9f31dB7wK2sLm8qRx5tV"),
        "cookie_secure": True,
        "cors_origins": ["https://terminal.example.com"],
        "allowed_hosts": ["terminal.example.com", "api"],
        "metrics_bearer_token": SecretStr("Metrics_2026_B7rN2wQ9xL4sT8vK6mP3"),
        "database_url": "postgresql+asyncpg://aurum:Db_2026_B7rN2wQ9xL@db:5432/aurum",
        "redis_url": "redis://:Redis_2026_K7mP3xV9qT@redis:6379/0",
    }
    values.update(overrides)
    return Settings.model_validate(values)


def test_production_configuration_fails_closed() -> None:
    assert production_settings().environment == "production"
    with pytest.raises(ValueError, match="HTTPS"):
        production_settings(cors_origins=["http://terminal.example.com"])
    with pytest.raises(ValueError, match="wildcard"):
        production_settings(allowed_hosts=["*"])
    with pytest.raises(ValueError, match="METRICS_BEARER_TOKEN"):
        production_settings(metrics_bearer_token=None)
    with pytest.raises(ValueError, match="exact HTTPS origins"):
        production_settings(cors_origins=["https://terminal.example.com/path"])
    with pytest.raises(ValueError, match="COOKIE_DOMAIN"):
        production_settings(cookie_domain="other.example.com")
    with pytest.raises(ValueError, match="JWT_SECRET"):
        production_settings(jwt_secret=SecretStr("replace-with-a-production-jwt-secret"))


@pytest.mark.asyncio
async def test_rate_limiter_reports_local_limits_and_bounds_key_growth() -> None:
    limiter = RateLimiter(None, local_capacity=1)
    first = await limiter.check("first", limit=2, window_seconds=60)
    second = await limiter.check("first", limit=2, window_seconds=60)
    rejected = await limiter.check("first", limit=2, window_seconds=60)
    capacity_rejected = await limiter.check("second", limit=2, window_seconds=60)
    assert first.allowed and first.remaining == 1 and first.backend == "local"
    assert second.allowed and second.remaining == 0
    assert not rejected.allowed and rejected.retry_after_seconds > 0
    assert not capacity_rejected.allowed


@pytest.mark.asyncio
async def test_provider_failover_stays_within_data_mode() -> None:
    metrics = MetricsRegistry()
    pool = ResilientMarketDataProvider(
        [FailingProvider("primary_demo", is_demo=True), DemoMarketDataProvider(0.25)],
        failure_threshold=1,
        recovery_seconds=30,
        metrics=metrics,
    )
    quote = await pool.get_quote("XAUUSD")
    assert quote.instrument == "XAUUSD"
    assert pool.descriptor.name == "demo_replay"
    assert pool.state["failover_count"] == 1
    assert 'capability="quotes"} 1' in metrics.render()

    with pytest.raises(ValueError, match="cannot share"):
        ResilientMarketDataProvider(
            [FailingProvider("demo", is_demo=True), FailingProvider("live", is_demo=False)],
            failure_threshold=1,
            recovery_seconds=30,
        )


@pytest.mark.asyncio
async def test_ai_gateway_failover_uses_the_next_authorized_endpoint() -> None:
    provider = FailoverAIProvider(
        [StubAIProvider("primary", fail=True), StubAIProvider("secondary", fail=False)]
    )
    result = await provider.synthesize(
        question="Analyze Gold",
        draft=cast(AIChatResponse, object()),
        evidence=[],
    )
    assert result.action == "WAIT"
    assert provider.descriptor.name == "secondary"


@pytest.mark.asyncio
async def test_runtime_health_reports_optional_redis_degradation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    metrics = MetricsRegistry()
    snapshot = await runtime_health(
        session_factory=session_factory,
        redis=None,
        stream=cast(MarketStreamService, FakeRuntimeStream()),
        hub=WebSocketHub(),
        limiter=RateLimiter(None),
        metrics=metrics,
        settings=Settings(
            environment="test",
            jwt_secret=SecretStr("test-secret-with-more-than-32-bytes"),
        ),
    )
    assert snapshot.status == "DEGRADED"
    assert snapshot.market_stream_running
    assert snapshot.active_provider == "demo_replay"
    assert {component.name: component.status for component in snapshot.components} == {
        "database": "OPERATIONAL",
        "redis": "DEGRADED",
        "market_stream": "OPERATIONAL",
    }


def test_metrics_labels_are_bounded_and_audit_payloads_are_redacted() -> None:
    metrics = MetricsRegistry()
    metrics.observe_http("GET", "/api/v1/setups/1234567890123456", 200, 0.125)
    rendered = metrics.render()
    assert "/api/v1/setups/:id" in rendered
    assert "aurum_http_request_duration_seconds_sum" in rendered

    payload = sanitized_audit_payload(
        {
            "provider": "authorized",
            "api_key": "must-not-appear",
            "nested": {"refreshToken": "must-not-appear-either"},
        }
    )
    assert payload["api_key"] == "[REDACTED]"
    assert payload["nested"]["refreshToken"] == "[REDACTED]"
    assert identity_fingerprint("Analyst@Example.com") == identity_fingerprint(
        " analyst@example.com "
    )


@pytest.mark.asyncio
async def test_api_guard_sets_limit_headers_normalizes_ids_and_rejects_large_bodies() -> None:
    settings = Settings(
        environment="test",
        jwt_secret=SecretStr("test-secret-with-more-than-32-bytes"),
        api_rate_limit=10,
        max_request_body_bytes=16_384,
    )
    metrics = MetricsRegistry()
    application = FastAPI()
    application.state.rate_limiter = RateLimiter(None)
    application.add_middleware(
        RequestBodyLimitMiddleware, max_bytes=settings.max_request_body_bytes
    )
    application.add_middleware(APIGuardMiddleware, settings=settings, metrics=metrics)
    application.add_middleware(RequestContextMiddleware, metrics=metrics)

    @application.get("/api/v1/ping")
    async def ping() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/api/v1/echo")
    async def echo(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/v1/ping", headers={"X-Request-ID": "invalid request id"})
        assert response.status_code == 200
        assert response.headers["X-RateLimit-Backend"] == "local"
        assert response.headers["X-Request-ID"] != "invalid request id"
        too_large = await client.post("/api/v1/echo", content=b"x" * 16_385)
        assert too_large.status_code == 413
        for _ in range(9):
            assert (await client.get("/api/v1/ping")).status_code == 200
        rejected = await client.get("/api/v1/ping")
        assert rejected.status_code == 429
        assert int(rejected.headers["Retry-After"]) > 0
