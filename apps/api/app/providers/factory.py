from __future__ import annotations

from app.core.config import Settings
from app.observability.metrics import MetricsRegistry
from app.providers.base import MarketDataProvider
from app.providers.demo import DemoMarketDataProvider
from app.providers.resilient import ResilientMarketDataProvider


def build_market_data_provider(
    settings: Settings, metrics: MetricsRegistry | None = None
) -> MarketDataProvider:
    if settings.data_mode == "demo":
        return ResilientMarketDataProvider(
            [DemoMarketDataProvider(settings.demo_tick_interval_seconds)],
            failure_threshold=settings.provider_failure_threshold,
            recovery_seconds=settings.provider_recovery_seconds,
            metrics=metrics,
        )
    raise RuntimeError(
        "Live mode was requested, but no authorized live adapter is installed. "
        "Configure the selected provider implementation before enabling live mode."
    )
