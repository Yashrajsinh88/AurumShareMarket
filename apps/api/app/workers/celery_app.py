from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from celery import Celery
from redis import Redis

from app.core.config import get_settings
from app.db.session import SessionFactory, close_database
from app.engines.setups.profiles import build_profiles
from app.providers.news import build_news_provider
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService

settings = get_settings()


async def _execute_async_job[T](job: Callable[[], Awaitable[T]]) -> T:
    """Run one Celery async job and release loop-bound database connections."""
    try:
        return await job()
    finally:
        await close_database()


def _run_async_job[T](job: Callable[[], Awaitable[T]]) -> T:
    return asyncio.run(_execute_async_job(job))


celery_app = Celery("aurum", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    enable_utc=True,
    timezone="UTC",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "poll-authorized-news-sources": {
            "task": "news.poll_sources",
            "schedule": settings.news_poll_interval_seconds,
        },
        "refresh-setup-scanner": {
            "task": "setups.scan",
            "schedule": settings.setup_scan_interval_seconds,
        },
    },
)


@celery_app.task(name="system.health_probe")  # type: ignore[untyped-decorator]
def health_probe() -> dict[str, str]:
    return {"status": "ok", "data_mode": settings.data_mode}


async def _poll_news_sources() -> dict[str, int | str]:
    provider = build_news_provider(
        enabled=settings.news_provider_enabled,
        provider_name=settings.news_provider_name,
    )
    service = NewsIntelligenceService(
        SessionFactory,
        provider,
        alert_importance_threshold=settings.news_alert_importance_threshold,
        reaction_window_minutes=settings.news_reaction_window_minutes,
        reaction_threshold_percent=settings.news_reaction_threshold_percent,
    )
    await service.initialize()
    results = await service.poll()
    return {
        "status": "ok",
        "received": len(results),
        "created": sum(item.created for item in results),
    }


@celery_app.task(name="news.poll_sources")  # type: ignore[untyped-decorator]
def poll_news_sources() -> dict[str, int | str]:
    return _run_async_job(_poll_news_sources)


async def _scan_setups() -> dict[str, int | str]:
    structure = StructureService(
        SessionFactory,
        warmup_candle_limit=settings.structure_warmup_candle_limit,
    )
    gold = GoldIntelligenceService(
        SessionFactory,
        structure,
        event_mode_lead_minutes=settings.gold_event_mode_lead_minutes,
    )
    india = IndiaIntelligenceService(SessionFactory, structure)
    news = NewsIntelligenceService(
        SessionFactory,
        build_news_provider(
            enabled=settings.news_provider_enabled,
            provider_name=settings.news_provider_name,
        ),
        alert_importance_threshold=settings.news_alert_importance_threshold,
        reaction_window_minutes=settings.news_reaction_window_minutes,
        reaction_threshold_percent=settings.news_reaction_threshold_percent,
    )
    profiles = build_profiles(
        gold_weights=settings.setup_gold_weights,
        india_weights=settings.setup_india_weights,
        ready_threshold=settings.setup_ready_threshold,
        forming_threshold=settings.setup_forming_threshold,
        minimum_completeness=settings.setup_minimum_completeness,
        gold_horizon_minutes=settings.setup_gold_horizon_minutes,
        india_horizon_minutes=settings.setup_india_horizon_minutes,
    )
    scanner = SetupScannerService(
        SessionFactory,
        structure,
        gold,
        india,
        news,
        profiles,
        action_labels_enabled=settings.enable_action_labels,
    )
    await structure.initialize()
    await gold.initialize()
    await india.initialize()
    await news.initialize()
    await scanner.initialize()
    summary = scanner.summary()
    return {
        "status": "ok",
        "scanned_instruments": summary.scanned_instruments,
        "ready": summary.ready,
        "forming": summary.forming,
        "wait": summary.wait,
    }


@celery_app.task(name="setups.scan")  # type: ignore[untyped-decorator]
def scan_setups() -> dict[str, int | str]:
    redis = Redis.from_url(settings.redis_url)
    lock = redis.lock(
        "aurum:setups:scan:v6",
        timeout=max(600, settings.setup_scan_interval_seconds * 10),
    )
    acquired = lock.acquire(blocking=False)
    if not acquired:
        redis.close()
        return {"status": "skipped", "reason": "scan_already_running"}
    try:
        return _run_async_job(_scan_setups)
    finally:
        if lock.owned():
            lock.release()
        redis.close()
