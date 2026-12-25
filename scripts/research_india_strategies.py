"""Research two predeclared NIFTY spot signals on authenticated Upstox 5-minute bars.

Run from repository root:
    apps/api/.venv/Scripts/python.exe scripts/research_india_strategies.py
No broker orders, option P&L, or stored market data are changed.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
from app.core.config import Settings

IST = ZoneInfo("Asia/Kolkata")
BASE = "https://api.upstox.com"
START = date(2026, 6, 1)
END = date(2026, 12, 11)


@dataclass(frozen=True)
class Bar:
    time: datetime
    open: float
    high: float
    low: float
    close: float

    @property
    def day(self) -> date:
        return self.time.date()


@dataclass(frozen=True)
class Trade:
    strategy: str
    day: date
    direction: int
    signal: datetime
    entry: float
    stop: float
    exit: float
    exit_reason: str

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def gross_r(self) -> float:
        return self.direction * (self.exit - self.entry) / self.risk

    def net_r(self, round_trip_points: float = 2.0) -> float:
        # Sensitivity in spot index points; this is not an executable index fill.
        return self.gross_r - round_trip_points / self.risk


def parse_bar(row: object) -> Bar:
    if not isinstance(row, list) or len(row) < 6:
        raise ValueError("Incomplete Upstox candle")
    timestamp = datetime.fromisoformat(str(row[0])).astimezone(IST)
    values = [float(value) for value in row[1:5]]
    bar = Bar(timestamp, *values)
    if (
        min(values) <= 0
        or bar.low > min(bar.open, bar.close)
        or bar.high < max(bar.open, bar.close)
    ):
        raise ValueError("Invalid Upstox OHLC")
    if bar.high < bar.low:
        raise ValueError("Inverted Upstox OHLC")
    return bar


async def fetch_bars(settings: Settings, start: date, end: date) -> list[Bar]:
    token = settings.upstox_access_token
    key = settings.upstox_symbol_map.get("NIFTY")
    if token is None or not key:
        raise ValueError(
            "UPSTOX_ACCESS_TOKEN and NIFTY instrument mapping are required"
        )
    headers = {
        "Authorization": f"Bearer {token.get_secret_value()}",
        "Accept": "application/json",
    }
    rows: dict[datetime, Bar] = {}
    async with httpx.AsyncClient(base_url=BASE, timeout=25) as client:
        current = start
        while current <= end:
            window_end = min(current + timedelta(days=27), end)
            path = (
                f"/v3/historical-candle/{quote(key, safe='')}/minutes/5/"
                f"{window_end.isoformat()}/{current.isoformat()}"
            )
            response = await client.get(path, headers=headers)
            if response.status_code != 200:
                raise RuntimeError(
                    f"Upstox history HTTP {response.status_code} for {current}"
                )
            payload = response.json()
            if payload.get("status") != "success" or not isinstance(
                payload.get("data"), dict
            ):
                raise ValueError(f"Upstox history rejected window starting {current}")
            candles = payload["data"].get("candles")
            if not isinstance(candles, list):
                raise TypeError(f"Upstox history missing candles for {current}")
            for raw in candles:
                bar = parse_bar(raw)
                if current <= bar.day <= window_end and 9 <= bar.time.hour <= 15:
                    rows[bar.time] = bar
            current = window_end + timedelta(days=1)
    return sorted(rows.values(), key=lambda item: item.time)


def sessions(bars: list[Bar]) -> list[tuple[date, list[Bar]]]:
    grouped: dict[date, list[Bar]] = defaultdict(list)
    for bar in bars:
        if (bar.time.hour, bar.time.minute) >= (9, 15) and (
            bar.time.hour,
            bar.time.minute,
        ) < (15, 30):
            grouped[bar.day].append(bar)
    result = []
    for day, day_bars in sorted(grouped.items()):
        day_bars.sort(key=lambda item: item.time)
        # Reject any day with a missing, duplicated, or out-of-sequence regular bar.
        expected = datetime(day.year, day.month, day.day, 9, 15, tzinfo=IST)
        if len(day_bars) == 75 and all(
            bar.time == expected + timedelta(minutes=5 * index)
            for index, bar in enumerate(day_bars)
        ):
            result.append((day, day_bars))
    return result


def atr_before(day_bars: list[Bar], signal_index: int) -> float | None:
    if signal_index < 14:
        return None
    ranges = []
    for index in range(signal_index - 13, signal_index + 1):
        bar, previous = day_bars[index], day_bars[index - 1]
        ranges.append(
            max(
                bar.high - bar.low,
                abs(bar.high - previous.close),
                abs(bar.low - previous.close),
            )
        )
    return mean(ranges)


def simulate(
    strategy: str,
    day_bars: list[Bar],
    signal_index: int,
    direction: int,
    stop: float,
    target_r: float = 1.5,
) -> Trade | None:
    if signal_index + 1 >= len(day_bars):
        return None
    signal, first = day_bars[signal_index], day_bars[signal_index + 1]
    entry = first.open
    risk = direction * (entry - stop)
    atr = atr_before(day_bars, signal_index)
    if atr is None or risk <= 0 or risk < 0.2 * atr or risk > 2 * atr:
        return None
    target = entry + direction * target_r * risk
    exit_price, reason = day_bars[-1].close, "session_close"
    for bar in day_bars[signal_index + 1 :]:
        # Intrabar order is unknown; a bar hitting both levels loses.
        if bar.low <= stop if direction == 1 else bar.high >= stop:
            exit_price, reason = stop, "stop"
            break
        if bar.high >= target if direction == 1 else bar.low <= target:
            exit_price, reason = target, "target"
            break
    return Trade(
        strategy, signal.day, direction, signal.time, entry, stop, exit_price, reason
    )


def liquidity_sweep(day_bars: list[Bar], previous: list[Bar]) -> Trade | None:
    high = max(bar.high for bar in previous)
    low = min(bar.low for bar in previous)
    for index, bar in enumerate(day_bars[:-1]):
        if (bar.time.hour, bar.time.minute) < (9, 45) or (
            bar.time.hour,
            bar.time.minute,
        ) > (14, 0):
            continue
        if bar.high > high and bar.close < high:
            trade = simulate("liquidity_sweep", day_bars, index, -1, bar.high)
        elif bar.low < low and bar.close > low:
            trade = simulate("liquidity_sweep", day_bars, index, 1, bar.low)
        else:
            continue
        if trade is not None:
            return trade
    return None


def opening_range_breakout(day_bars: list[Bar]) -> Trade | None:
    opening = day_bars[:6]
    if len(opening) != 6 or opening[-1].time.hour != 9 or opening[-1].time.minute != 40:
        return None
    high = max(bar.high for bar in opening)
    low = min(bar.low for bar in opening)
    for index in range(14, len(day_bars) - 1):
        bar = day_bars[index]
        if (bar.time.hour, bar.time.minute) > (14, 0):
            break
        atr = atr_before(day_bars, index)
        if atr is None:
            continue
        if bar.close > high and day_bars[index - 1].close <= high:
            trade = simulate(
                "opening_range_breakout", day_bars, index, 1, bar.close - atr
            )
        elif bar.close < low and day_bars[index - 1].close >= low:
            trade = simulate(
                "opening_range_breakout", day_bars, index, -1, bar.close + atr
            )
        else:
            continue
        if trade is not None:
            return trade
    return None


def evaluate(bars: list[Bar]) -> dict[str, object]:
    trading_days = sessions(bars)
    if len(trading_days) < 80:
        return {
            "status": "INSUFFICIENT_DATA",
            "complete_sessions": len(trading_days),
            "required_sessions": 80,
            "reason": "At least 80 complete sessions are required before reporting signal statistics.",
        }
    split = int(len(trading_days) * 0.7)
    trades: list[Trade] = []
    for position in range(1, len(trading_days)):
        _, previous = trading_days[position - 1]
        _, day_bars = trading_days[position]
        for trade in (
            liquidity_sweep(day_bars, previous),
            opening_range_breakout(day_bars),
        ):
            if trade is not None:
                trades.append(trade)
    results: list[dict[str, object]] = []
    for name in ("liquidity_sweep", "opening_range_breakout"):
        for label, segment in (
            ("development", trading_days[:split]),
            ("holdout", trading_days[split:]),
        ):
            days = {day for day, _ in segment}
            subset = [
                trade
                for trade in trades
                if trade.strategy == name and trade.day in days
            ]
            if not subset:
                results.append(
                    {"strategy": name, "segment": label, "status": "NO_TRADES"}
                )
                continue
            results.append(
                {
                    "strategy": name,
                    "segment": label,
                    "status": "DESCRIPTIVE_ONLY",
                    "sessions": len(segment),
                    "trades": len(subset),
                    "wins": sum(trade.gross_r > 0 for trade in subset),
                    "mean_gross_r": round(mean(trade.gross_r for trade in subset), 3),
                    "mean_r_after_2_spot_points": round(
                        mean(trade.net_r() for trade in subset), 3
                    ),
                    "stop_count": sum(trade.exit_reason == "stop" for trade in subset),
                    "target_count": sum(
                        trade.exit_reason == "target" for trade in subset
                    ),
                }
            )
    return {
        "status": "RESEARCH_ONLY",
        "instrument": "NIFTY spot index",
        "provider": "upstox",
        "timeframe": "5m",
        "first_bar": bars[0].time.isoformat(),
        "last_bar": bars[-1].time.isoformat(),
        "complete_sessions": len(trading_days),
        "holdout_first_day": trading_days[split][0].isoformat(),
        "results": results,
        "limits": [
            "The spot index cannot be traded directly; these are directional signals, not option P&L.",
            "2 index points of round-trip friction are a sensitivity, not option bid/ask or charges.",
            "No 3-minute futures, historical option premiums, Greeks, fees, taxes, or live fills.",
            "One-year data from one market regime does not establish a durable edge.",
        ],
    }


async def main() -> None:
    settings = Settings(_env_file=ROOT / ".env.live")  # type: ignore[call-arg]
    bars = await fetch_bars(settings, START, END)
    print(json.dumps(evaluate(bars), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
