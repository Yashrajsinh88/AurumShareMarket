"""Validate live configuration without printing credentials or upstream response bodies."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))
from app.core.config import Settings
from app.providers.factory import build_market_data_provider
from app.schemas.common import DataMode, Timeframe


async def run(env_file: str, probe: bool) -> int:
    try:
        settings = Settings(_env_file=env_file)  # type: ignore[call-arg]
        if settings.data_mode != "live":
            print("Set DATA_MODE=live in the dedicated live environment file.")
            return 1
        provider = build_market_data_provider(settings)
    except (ValueError, RuntimeError):
        print(
            "Configuration incomplete: check provider name, credentials "
            "and every India instrument mapping."
        )
        return 1
    print("Live configuration validated; credentials are not displayed.")
    if not probe:
        print("No vendor requests sent. Run with --probe to verify account access.")
        return 0
    symbols = sorted(set(settings.upstox_symbol_map) - settings.live_disabled_symbols)
    if settings.live_provider_name == "twelve_upstox":
        symbols.insert(0, "XAUUSD")
    for symbol in symbols:
        try:
            quote = await provider.get_quote(symbol)
            candles = await provider.get_candles(symbol, Timeframe.M5, 2)
            if quote.data_mode is not DataMode.LIVE or not candles:
                raise ValueError("Invalid live response")
            print(
                f"{symbol}: source={quote.source}, freshness={quote.freshness}, "
                f"completed_candles={len(candles)}"
            )
        except (ValueError, RuntimeError, KeyError) as exc:
            print(
                f"{symbol}: unavailable ({type(exc).__name__}); "
                "check token, entitlement and mapping."
            )
            return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env.live")
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args.env_file, args.probe)))
