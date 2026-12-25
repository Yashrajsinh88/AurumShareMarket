"""CLI: fetch immutable source snapshots or replay them without network access."""

from __future__ import annotations

import argparse
import asyncio
import csv
import gzip
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.providers.upstox import UpstoxMarketDataProvider
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services import equity_swing
from app.services.equity_swing import (
    ACTION_BOUNDARIES,
    EquityDataset,
    EquityTrade,
    SwingConfig,
    action_audit,
    daily_rows,
    run_equity_swing,
)
from app.services.instruments import list_instruments
from app.services.orb_paper import IST


def save_dataset(path: Path, dataset: EquityDataset) -> str:
    payload = dataset.model_dump_json(indent=2).encode()
    checksum = hashlib.sha256(payload).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(payload)
    path.with_suffix(path.suffix + ".sha256").write_text(checksum, encoding="ascii")
    return checksum


def load_dataset(path: Path) -> tuple[EquityDataset, str]:
    payload = path.read_bytes()
    checksum = hashlib.sha256(payload).hexdigest()
    if checksum != path.with_suffix(path.suffix + ".sha256").read_text(encoding="ascii").strip():
        raise ValueError("Dataset checksum mismatch")
    return EquityDataset.model_validate_json(payload), checksum


async def fetch_dataset(settings: Settings, start: date, end: date) -> EquityDataset:
    if settings.data_mode != "live" or settings.upstox_access_token is None:
        raise ValueError("Authorized Upstox live configuration required")
    now = datetime.now(UTC)
    if end >= now.astimezone(IST).date():
        raise ValueError("Use a completed historical end date")
    engine = create_async_engine(settings.database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            instruments = await list_instruments(session)
            excluded = {
                i.symbol: "Disabled in live configuration; not substituted"
                for i in instruments
                if i.market == "INDIA"
                and i.asset_class == "EQUITY"
                and i.symbol in settings.live_disabled_symbols
            }
            symbols = sorted(
                i.symbol
                for i in instruments
                if i.market == "INDIA"
                and i.asset_class == "EQUITY"
                and i.symbol not in settings.live_disabled_symbols
            )
    finally:
        await engine.dispose()
    keys = {
        s: settings.upstox_symbol_map[s]
        for s in ["NIFTY", *symbols]
        if s in settings.upstox_symbol_map
    }
    errors = {s: "Missing configured Upstox instrument key" for s in symbols if s not in keys}
    current_symbols: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=30) as master_client:
        try:
            response = await master_client.get(
                "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
            )
            response.raise_for_status()
            master: list[dict[str, Any]] = json.loads(gzip.decompress(response.content))
            names = {row["instrument_key"]: row.get("trading_symbol", "UNKNOWN") for row in master}
            current_symbols = {
                symbol: names.get(key, "NOT_IN_CURRENT_MASTER") for symbol, key in keys.items()
            }
        except (httpx.HTTPError, ValueError, OSError, KeyError):
            errors["instrument_master"] = "Current symbol lookup unavailable"
    candles: dict[str, list[NormalizedCandle]] = {}
    async with httpx.AsyncClient(base_url="https://api.upstox.com", timeout=30) as client:
        provider = UpstoxMarketDataProvider(
            access_token=settings.upstox_access_token.get_secret_value(),
            symbol_map=keys,
            timeout_seconds=30,
            quote_stale_after_seconds=15,
            client=client,
        )
        for symbol in keys:
            gathered: list[NormalizedCandle] = []
            cursor = start - timedelta(days=160)
            try:
                while cursor <= end:
                    last = min(cursor + timedelta(days=364), end)
                    gathered.extend(
                        await provider.get_historical_candles(symbol, Timeframe.D1, cursor, last)
                    )
                    cursor = last + timedelta(days=1)
                # Reject conflicting overlapping vendor windows instead of silently overwriting.
                unique: dict[datetime, NormalizedCandle] = {}
                for bar in gathered:
                    if bar.timestamp in unique:
                        old = unique[bar.timestamp]
                        if (old.open, old.high, old.low, old.close, old.volume) != (
                            bar.open,
                            bar.high,
                            bar.low,
                            bar.close,
                            bar.volume,
                        ):
                            raise ValueError("Conflicting vendor candles")
                    unique[bar.timestamp] = bar
                candles[symbol] = sorted(unique.values(), key=lambda b: b.timestamp)
            except (httpx.HTTPError, RuntimeError, ValueError, KeyError):
                errors[symbol] = "Historical fetch failed; no partial series substituted"
    return EquityDataset(
        fetched_at=now,
        selection_date=now.astimezone(IST).date(),
        start=start,
        end=end,
        instrument_keys=keys,
        current_symbols=current_symbols,
        candles=candles,
        fetch_errors=errors,
        actions=ACTION_BOUNDARIES,
        excluded_symbols=excluded,
    )


def write_report(output: Path, dataset: EquityDataset, checksum: str, config: SwingConfig) -> None:
    report = run_equity_swing(dataset, config)
    report["dataset_sha256"] = checksum
    report["engine_sha256"] = hashlib.sha256(Path(equity_swing.__file__).read_bytes()).hexdigest()
    report["instrument_keys"] = dataset.instrument_keys
    report["current_symbols"] = dataset.current_symbols
    output.mkdir(parents=True, exist_ok=False)
    (output / "report.json").write_text(json.dumps(report, default=str, indent=2), encoding="utf-8")
    with (output / "trades.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(EquityTrade.model_fields))
        writer.writeheader()
        for item in cast(list[dict[str, object]], report["trades"]):
            writer.writerow(item)
    skip_rows = [
        item
        for item in cast(list[dict[str, object]], report["signal_audit"])
        if item["status"] == "SKIPPED"
    ]
    skip_rows.extend(
        {"symbol": symbol, "status": "EXCLUDED", "reason": reason}
        for symbol, reason in dataset.excluded_symbols.items()
    )
    skip_rows.extend(
        {"symbol": symbol, "status": "EXCLUDED", "reason": reason}
        for symbol, reason in dataset.fetch_errors.items()
        if symbol in dataset.instrument_keys
    )
    skip_rows.extend(
        {
            "symbol": trade["symbol"],
            "signal_day": trade["signal_day"],
            "status": "INVALID_TRADE",
            "reason": trade["reason"],
        }
        for trade in cast(list[dict[str, object]], report["trades"])
        if trade["status"] == "INVALID"
    )
    with (output / "skips.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["symbol", "signal_day", "status", "reason"])
        writer.writeheader()
        for item in skip_rows:
            writer.writerow({key: item.get(key) for key in writer.fieldnames})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--fetch-only", action="store_true")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.fetch or args.fetch_only:
        if not args.start or not args.end:
            parser.error("--start and --end are required for fetching")
        settings = Settings(_env_file=args.env_file)
        dataset = asyncio.run(fetch_dataset(settings, args.start, args.end))
        checksum = save_dataset(args.dataset, dataset)
    else:
        dataset, checksum = load_dataset(args.dataset)
    if args.fetch_only:
        rows = {s: daily_rows(s, bars, dataset.fetched_at) for s, bars in dataset.candles.items()}
        print(
            json.dumps(
                {
                    "dataset_sha256": checksum,
                    "instrument_keys": dataset.instrument_keys,
                    "current_symbols": dataset.current_symbols,
                    "adjustment_audit": action_audit(dataset, rows),
                    "fetch_errors": dataset.fetch_errors,
                },
                default=str,
                indent=2,
            )
        )
        return
    if not args.config or not args.output:
        parser.error("--config and --output required; all cost fields must be explicit")
    config = SwingConfig.model_validate_json(args.config.read_text(encoding="utf-8"))
    write_report(args.output, dataset, checksum, config)
    print(f"Saved research report and trade CSV to {args.output}")


def cli() -> None:
    try:
        main()
    except Exception as exc:
        # Settings/connection exceptions can contain credentials. Never echo them.
        raise SystemExit(
            f"Research failed ({type(exc).__name__}). Check configuration, "
            "database/provider availability and dataset integrity. No result was certified."
        ) from None


if __name__ == "__main__":
    cli()
