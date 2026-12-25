from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from redis.asyncio import Redis
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import models as registered_models  # noqa: F401
from app.ai.provider import build_ai_provider
from app.ai.tools import AIMarketToolRegistry
from app.api.router import api_router, websocket_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import (
    APIGuardMiddleware,
    RequestBodyLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.product import get_product_brand
from app.db.session import SessionFactory, close_database, initialize_database
from app.engines.data_quality import DataQualityEngine
from app.engines.setups.profiles import build_profiles
from app.observability.metrics import MetricsRegistry
from app.observability.version import PRODUCTION_HARDENING_VERSION
from app.providers.factory import build_market_data_provider
from app.providers.news import build_news_provider
from app.services.ai import AICommandCenterService
from app.services.alerts import AlertCenterService
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.operations import RuntimeHealthMonitor
from app.services.rate_limit import RateLimiter
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.services.why_moved import WhyMovedService
from app.websocket.hub import WebSocketHub

settings = get_settings()
configure_logging(settings.log_level)
logger = structlog.get_logger(__name__)


async def _connect_redis() -> Redis | None:
    client = cast(Redis, Redis.from_url(settings.redis_url, decode_responses=True))
    try:
        await client.ping()
    except Exception as exc:
        await logger.awarning("redis_unavailable", error_type=type(exc).__name__)
        await client.aclose()
        return None
    return client


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    await initialize_database()
    redis = await _connect_redis()
    hub = WebSocketHub()
    alerts = AlertCenterService(SessionFactory, hub=hub, page_limit=settings.alert_page_limit)
    quality = DataQualityEngine(settings.abnormal_price_change_ratio)
    metrics: MetricsRegistry = application.state.metrics
    provider = build_market_data_provider(settings, metrics)
    structure = StructureService(
        SessionFactory,
        warmup_candle_limit=settings.structure_warmup_candle_limit,
    )
    gold = GoldIntelligenceService(
        SessionFactory,
        structure,
        event_mode_lead_minutes=settings.gold_event_mode_lead_minutes,
        enabled=settings.data_mode == "demo" or settings.live_provider_name == "twelve_upstox",
    )
    india = IndiaIntelligenceService(SessionFactory, structure)
    news_provider = build_news_provider(
        enabled=settings.news_provider_enabled,
        provider_name=settings.news_provider_name,
    )
    news = NewsIntelligenceService(
        SessionFactory,
        news_provider,
        hub=hub,
        alert_importance_threshold=settings.news_alert_importance_threshold,
        reaction_window_minutes=settings.news_reaction_window_minutes,
        reaction_threshold_percent=settings.news_reaction_threshold_percent,
        alert_center=alerts if settings.alerts_enabled else None,
    )
    setup_profiles = build_profiles(
        gold_weights=settings.setup_gold_weights,
        india_weights=settings.setup_india_weights,
        ready_threshold=settings.setup_ready_threshold,
        forming_threshold=settings.setup_forming_threshold,
        minimum_completeness=settings.setup_minimum_completeness,
        gold_horizon_minutes=settings.setup_gold_horizon_minutes,
        india_horizon_minutes=settings.setup_india_horizon_minutes,
    )
    setups = SetupScannerService(
        SessionFactory,
        structure,
        gold,
        india,
        news,
        setup_profiles,
        action_labels_enabled=settings.enable_action_labels,
        hub=hub,
        alert_center=alerts if settings.alerts_enabled else None,
        alert_setup_ready_quality=settings.alert_setup_ready_quality,
        alerts_setup_invalidation=settings.alerts_setup_invalidation,
    )
    why_moved = WhyMovedService(
        SessionFactory,
        structure,
        gold,
        india,
        news,
        primary_threshold=settings.why_moved_primary_threshold,
        high_confidence_threshold=settings.why_moved_high_confidence_threshold,
        medium_confidence_threshold=settings.why_moved_medium_confidence_threshold,
        volume_expansion_ratio=settings.why_moved_volume_expansion_ratio,
        maximum_timeline_events=settings.why_moved_maximum_timeline_events,
    )
    stream = MarketStreamService(
        provider=provider,
        session_factory=SessionFactory,
        redis=redis,
        quality_engine=quality,
        hub=hub,
        max_candle_limit=settings.max_candle_limit,
        live_history_bootstrap_limit=settings.live_history_bootstrap_limit,
        quote_stale_after_seconds=settings.quote_stale_after_seconds,
        structure_service=structure,
        gold_service=gold,
        india_service=india,
        setup_scanner_service=setups,
        metrics=metrics,
        reconnect_initial_seconds=settings.stream_reconnect_initial_seconds,
        reconnect_max_seconds=settings.stream_reconnect_max_seconds,
    )
    await stream.initialize()
    await news.initialize()
    await setups.initialize()
    await why_moved.initialize()
    ai_tools = AIMarketToolRegistry(
        SessionFactory,
        structure,
        gold,
        india,
        news,
        setups,
        why_moved,
    )
    ai = AICommandCenterService(
        SessionFactory,
        ai_tools,
        build_ai_provider(settings),
    )
    await ai.initialize()
    application.state.redis = redis
    application.state.rate_limiter = RateLimiter(
        redis, local_capacity=settings.rate_limit_local_capacity
    )
    application.state.websocket_hub = hub
    application.state.market_stream = stream
    application.state.structure_service = structure
    application.state.gold_intelligence_service = gold
    application.state.india_intelligence_service = india
    application.state.news_intelligence_service = news
    application.state.alert_center_service = alerts
    application.state.setup_scanner_service = setups
    application.state.why_moved_service = why_moved
    application.state.ai_command_center_service = ai
    application.state.runtime_health_monitor = RuntimeHealthMonitor(
        session_factory=SessionFactory,
        redis=redis,
        stream=stream,
        hub=hub,
        limiter=application.state.rate_limiter,
        metrics=metrics,
        settings=settings,
    )
    stream.start()
    await logger.ainfo(
        "application_started",
        environment=settings.environment,
        data_mode=settings.data_mode,
        provider=provider.descriptor.name,
        hardening_version=PRODUCTION_HARDENING_VERSION,
    )
    try:
        yield
    finally:
        await stream.stop()
        if redis is not None:
            await redis.aclose()
        await close_database()
        await logger.ainfo("application_stopped")


def create_app() -> FastAPI:
    brand = get_product_brand()
    metrics = MetricsRegistry()
    application = FastAPI(
        title=f"{brand.name} API",
        version="0.9.0",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.environment != "production" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.environment != "production" else None,
    )
    application.state.metrics = metrics
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
    )
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    application.add_middleware(
        SecurityHeadersMiddleware, production=settings.environment == "production"
    )
    application.add_middleware(
        RequestBodyLimitMiddleware, max_bytes=settings.max_request_body_bytes
    )
    application.add_middleware(APIGuardMiddleware, settings=settings, metrics=metrics)
    application.add_middleware(RequestContextMiddleware, metrics=metrics)
    application.include_router(api_router)
    application.include_router(websocket_router)

    @application.get("/health/live", include_in_schema=False)
    async def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/health/ready", include_in_schema=False)
    async def readiness(request: Request) -> JSONResponse:
        snapshot = await request.app.state.runtime_health_monitor.snapshot()
        return JSONResponse(
            status_code=503 if snapshot.status == "NOT_READY" else 200,
            content=snapshot.model_dump(mode="json"),
        )

    @application.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request) -> PlainTextResponse:
        if not settings.metrics_enabled:
            return PlainTextResponse("not found\n", status_code=404)
        configured = settings.metrics_bearer_token
        if configured is not None:
            supplied = request.headers.get("authorization", "")
            expected = f"Bearer {configured.get_secret_value()}"
            if not hmac.compare_digest(supplied, expected):
                return PlainTextResponse("authentication required\n", status_code=401)
        request.app.state.metrics.set_gauge(
            "aurum_websocket_connections",
            request.app.state.websocket_hub.connection_count,
        )
        return PlainTextResponse(
            request.app.state.metrics.render(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        await logger.aexception(
            "unhandled_error",
            path=request.url.path,
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={
                "type": "about:blank",
                "title": "Service temporarily unavailable",
                "status": 500,
                "detail": "The request could not be completed. No market data was substituted.",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    return application


app = create_app()
