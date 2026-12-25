from __future__ import annotations

from app.core.config import Settings
from app.observability.metrics import MetricsRegistry
from app.providers.base import MarketDataProvider
from app.providers.composite_live import TwelveDataUpstoxMarketDataProvider
from app.providers.demo import DemoMarketDataProvider
from app.providers.resilient import ResilientMarketDataProvider
from app.providers.twelve_data import TwelveDataMarketDataProvider
from app.providers.upstox import UpstoxMarketDataProvider
from app.services.instruments import DEFAULT_INSTRUMENTS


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
    if settings.live_provider_name not in {"upstox", "twelve_upstox"}:
        raise RuntimeError("The requested live provider is not installed")
    if settings.upstox_access_token is None:
        raise RuntimeError("Live provider credentials are unavailable")

    india_symbols = frozenset(
        str(instrument["symbol"])
        for instrument in DEFAULT_INSTRUMENTS
        if instrument["market"] == "INDIA"
    )
    if settings.live_disabled_symbols - india_symbols or settings.live_disabled_symbols & {
        "NIFTY",
        "BANKNIFTY",
    }:
        raise RuntimeError("Only non-benchmark India instruments may be disabled")
    india_symbols = india_symbols - settings.live_disabled_symbols
    missing_symbols = sorted(india_symbols - set(settings.upstox_symbol_map))
    if missing_symbols:
        raise RuntimeError(
            "UPSTOX_SYMBOL_MAP is missing required instruments: " + ", ".join(missing_symbols)
        )
    twelve_data = None
    if settings.live_provider_name == "twelve_upstox":
        if settings.twelve_data_api_key is None:
            raise RuntimeError("Gold credentials are unavailable")
        twelve_data = TwelveDataMarketDataProvider(
            api_key=settings.twelve_data_api_key.get_secret_value(),
            timeout_seconds=settings.twelve_data_timeout_seconds,
            quote_stale_after_seconds=settings.quote_stale_after_seconds,
        )
    provider = TwelveDataUpstoxMarketDataProvider(
        twelve_data=twelve_data,
        upstox=UpstoxMarketDataProvider(
            access_token=settings.upstox_access_token.get_secret_value(),
            symbol_map=settings.upstox_symbol_map,
            timeout_seconds=settings.upstox_timeout_seconds,
            quote_stale_after_seconds=settings.quote_stale_after_seconds,
        ),
        india_symbols=india_symbols,
        poll_interval_seconds=settings.live_poll_interval_seconds,
    )
    return ResilientMarketDataProvider(
        [provider],
        failure_threshold=settings.provider_failure_threshold,
        recovery_seconds=settings.provider_recovery_seconds,
        metrics=metrics,
    )
