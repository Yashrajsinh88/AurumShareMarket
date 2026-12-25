from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, time, timedelta

from celery import Celery
from redis import Redis

from app.core.config import get_settings
from app.db.session import SessionFactory, close_database
from app.engines.setups.profiles import build_profiles
from app.providers.news import build_news_provider
from app.providers.upstox import UpstoxMarketDataProvider
from app.services.alerts import AlertCenterService
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.news import NewsIntelligenceService
from app.services.option_capture import OptionChainRecorder
from app.services.orb_journal import append_paper_result, load_paper_result
from app.services.orb_paper import IST
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.services.sweep_paper import (
    TERMINAL,
    SweepPaperState,
    advance,
    append,
    expire_overdue,
    latest,
    recorded_quotes,
)
from app.services.sweep_signal import load_sweep_snapshot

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
        "prune-dismissed-alerts": {
            "task": "alerts.prune_dismissed",
            "schedule": 86400,
        },
        **(
            {
                "capture-nifty-option-chain": {
                    "task": "options.capture",
                    "schedule": settings.option_capture_interval_seconds,
                },
                "journal-nifty-sweep": {
                    "task": "options.sweep_journal",
                    "schedule": settings.option_capture_interval_seconds,
                    "options": {"expires": settings.option_capture_interval_seconds},
                },
                "journal-nifty-orb": {
                    "task": "options.orb_journal",
                    "schedule": settings.option_capture_interval_seconds,
                    "options": {"expires": settings.option_capture_interval_seconds},
                },
            }
            if settings.option_capture_enabled
            else {}
        ),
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
        alert_center=AlertCenterService(SessionFactory) if settings.alerts_enabled else None,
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
        enabled=settings.data_mode == "demo" or settings.live_provider_name == "twelve_upstox",
    )
    india = IndiaIntelligenceService(SessionFactory, structure)
    alert_center = AlertCenterService(SessionFactory)
    news = NewsIntelligenceService(
        SessionFactory,
        build_news_provider(
            enabled=settings.news_provider_enabled,
            provider_name=settings.news_provider_name,
        ),
        alert_importance_threshold=settings.news_alert_importance_threshold,
        reaction_window_minutes=settings.news_reaction_window_minutes,
        reaction_threshold_percent=settings.news_reaction_threshold_percent,
        alert_center=alert_center if settings.alerts_enabled else None,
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
        alert_center=alert_center if settings.alerts_enabled else None,
        alert_setup_ready_quality=settings.alert_setup_ready_quality,
        alerts_setup_invalidation=settings.alerts_setup_invalidation,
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


async def _prune_dismissed_alerts() -> dict[str, int | str]:
    removed = await AlertCenterService(SessionFactory).prune_dismissed(
        settings.alert_retention_days
    )
    return {"status": "ok", "removed": removed}


@celery_app.task(name="alerts.prune_dismissed")  # type: ignore[untyped-decorator]
def prune_dismissed_alerts() -> dict[str, int | str]:
    return _run_async_job(_prune_dismissed_alerts)


async def _capture_nifty_options() -> dict[str, int | str]:
    token = settings.upstox_access_token
    if token is None:
        raise RuntimeError("Upstox token is required for option capture")
    provider = UpstoxMarketDataProvider(
        access_token=token.get_secret_value(),
        symbol_map=settings.upstox_symbol_map,
        timeout_seconds=settings.upstox_timeout_seconds,
        quote_stale_after_seconds=settings.quote_stale_after_seconds,
    )
    return await OptionChainRecorder(
        SessionFactory,
        provider,
        strikes_each_side=settings.option_capture_strikes_each_side,
    ).capture()


@celery_app.task(name="options.capture")  # type: ignore[untyped-decorator]
def capture_nifty_options() -> dict[str, int | str]:
    if not settings.option_capture_enabled:
        return {"status": "skipped", "reason": "capture_disabled"}
    redis = Redis.from_url(settings.redis_url)
    lock = redis.lock(
        "aurum:options:capture:nifty:v1",
        timeout=max(60, settings.option_capture_interval_seconds * 2),
    )
    acquired = lock.acquire(blocking=False)
    if not acquired:
        redis.close()
        return {"status": "skipped", "reason": "capture_already_running"}
    try:
        return _run_async_job(_capture_nifty_options)
    finally:
        if lock.owned():
            lock.release()
        redis.close()


async def _journal_nifty_orb(now: datetime) -> dict[str, str | bool]:
    async with SessionFactory() as session:
        result = await load_paper_result(
            session,
            now.astimezone(IST).date(),
            now,
            units=settings.orb_paper_units,
            round_trip_cost=settings.orb_paper_round_trip_cost,
            quote_window=timedelta(seconds=settings.option_capture_interval_seconds * 2),
        )
        if result.range_high is None:
            return {"status": result.status, "saved": False}
        saved = await append_paper_result(session, result, now)
        return {"status": result.status, "saved": saved}


@celery_app.task(name="options.orb_journal")  # type: ignore[untyped-decorator]
def journal_nifty_orb() -> dict[str, str | bool]:
    now = datetime.now(UTC)
    local = now.astimezone(IST)
    if (
        not settings.option_capture_enabled
        or local.weekday() >= 5
        or not time(9, 45) <= local.time() < time(16)
    ):
        return {"status": "outside_journal_window", "saved": False}
    redis = Redis.from_url(settings.redis_url)
    lock = redis.lock("aurum:options:orb-journal:v1", timeout=120)
    try:
        if not lock.acquire(blocking=False):
            return {"status": "already_running", "saved": False}
        return _run_async_job(lambda: _journal_nifty_orb(now))
    finally:
        if lock.owned():
            lock.release()
        redis.close()


async def _journal_nifty_sweep(now: datetime) -> dict[str, str | bool]:
    day = now.astimezone(IST).date()
    async with SessionFactory() as session:
        await expire_overdue(session, now, day)
        previous = await latest(session, day)
        if previous is None:
            snapshot = await load_sweep_snapshot(session, day, now)
            if snapshot.signal is None:
                return {"status": snapshot.status, "saved": False}
            state = SweepPaperState(snapshot=snapshot, first_seen=now)
            if snapshot.status != "SIGNAL":
                state.status, state.reason = "SKIPPED", snapshot.status
            await append(session, state, now, None)
            previous = await latest(session, day)
            assert previous is not None
        state = SweepPaperState.model_validate(previous.result)
        if state.status in TERMINAL:
            return {"status": state.status, "saved": False}
        token = settings.upstox_access_token
        if token is None:
            return {"status": "MISSING_TOKEN", "saved": False}
        provider = UpstoxMarketDataProvider(
            access_token=token.get_secret_value(),
            symbol_map=settings.upstox_symbol_map,
            timeout_seconds=settings.upstox_timeout_seconds,
            quote_stale_after_seconds=settings.quote_stale_after_seconds,
        )
        contracts = []
        minutes = []
        try:
            if state.contract is None:
                contracts = await provider.get_option_contracts()
            if state.entry is not None:
                minutes = await provider.get_nifty_minutes()
        except Exception:
            # Provider exceptions are not logged: they may contain credentials.
            pass
        result = advance(state, await recorded_quotes(session, day, now), minutes, contracts, now)
        saved = await append(session, result, now, previous)
        return {"status": result.status, "saved": saved}


@celery_app.task(name="options.sweep_journal")  # type: ignore[untyped-decorator]
def journal_nifty_sweep() -> dict[str, str | bool]:
    now = datetime.now(UTC)
    local = now.astimezone(IST)
    if (
        settings.data_mode != "live"
        or not settings.option_capture_enabled
        or local.weekday() >= 5
        or not time(9, 15) <= local.time() < time(16)
    ):
        return {"status": "outside_journal_window", "saved": False}
    redis = Redis.from_url(settings.redis_url)
    lock = redis.lock("aurum:options:sweep-journal:v1", timeout=120)
    try:
        if not lock.acquire(blocking=False):
            return {"status": "already_running", "saved": False}
        return _run_async_job(lambda: _journal_nifty_sweep(now))
    finally:
        if lock.owned():
            lock.release()
        redis.close()
