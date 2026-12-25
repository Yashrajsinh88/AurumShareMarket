"""Sweep + CHOCH research signals; no orders, fills or option P&L."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.services.nse_calendar import NSE_FO_CLOSED_2026
from app.services.orb_paper import BAR, SpotBar, atr_at, session_time, utc


class SweepSignal(BaseModel):
    sweep_at: datetime
    confirmed_at: datetime
    side: Literal["CE", "PE"]
    reference_close: Decimal
    structure_level: Decimal
    atr: Decimal
    spot_stop: Decimal
    spot_target: Decimal


class SweepSnapshot(BaseModel):
    strategy: str = "nifty-sweep-choch-v1"
    label: str = "Research only"
    session: date
    evaluated_at: datetime
    status: str
    reason: str
    previous_session: date | None = None
    previous_high: Decimal | None = None
    previous_low: Decimal | None = None
    last_completed_at: datetime | None = None
    missing_at: datetime | None = None
    signal: SweepSignal | None = None
    execution_status: str = "NOT_EXECUTED"


def _pivot(bars: Sequence[SpotBar], sweep: int, direction: int) -> Decimal | None:
    # Strict 2-left / 2-right pivot, confirmed BEFORE the sweep candle.
    for index in range(sweep - 3, 1, -1):
        level = bars[index].high if direction == 1 else bars[index].low
        neighbours = [
            bars[j].high if direction == 1 else bars[j].low
            for j in range(index - 2, index + 3)
            if j != index
        ]
        if (direction == 1 and level > max(neighbours)) or (
            direction == -1 and level < min(neighbours)
        ):
            return level
    return None


def first_sweep_signal(
    bars: Sequence[SpotBar], previous_high: Decimal, previous_low: Decimal
) -> SweepSignal | None:
    """Caller supplies contiguous, completed 5m regular-session bars starting 09:15.

    Frozen research rules: sweep index 14..57, confirmation in the next 1..3
    bars through index 57. Earliest confirmation wins; ties prefer older sweep.
    ATR is the arithmetic mean of 14 true ranges, not Wilder smoothing.
    """
    first: SweepSignal | None = None
    for index in range(14, min(58, len(bars))):
        bar = bars[index]
        up = bar.low < previous_low < bar.close < previous_high
        down = bar.high > previous_high > bar.close > previous_low
        if up == down:
            continue
        direction = 1 if up else -1
        level = _pivot(bars, index, direction)
        if level is None:
            continue
        for confirmation in range(index + 1, min(index + 4, 58, len(bars))):
            close = bars[confirmation].close
            if direction * (close - level) <= 0:
                continue
            atr = atr_at(bars, confirmation)
            if atr <= 0:
                continue
            candidate = SweepSignal(
                sweep_at=utc(bar.timestamp) + BAR,
                confirmed_at=utc(bars[confirmation].timestamp) + BAR,
                side="CE" if up else "PE",
                reference_close=close,
                structure_level=level,
                atr=atr,
                spot_stop=close - direction * atr,
                spot_target=close + direction * Decimal("1.5") * atr,
            )
            if first is None or candidate.confirmed_at < first.confirmed_at:
                first = candidate
            break
    return first


def _valid(bar: SpotBar) -> bool:
    prices = (bar.open, bar.high, bar.low, bar.close)
    return all(p.is_finite() and p > 0 for p in prices) and (
        bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high
    )


def _prefix(
    candles: Sequence[SpotBar], day: date, until: datetime
) -> tuple[list[SpotBar], datetime | None]:
    start, end = session_time(day, 9, 15), session_time(day, 15, 30)
    selected = sorted(
        (b for b in candles if start <= utc(b.timestamp) < end and utc(b.timestamp) + BAR <= until),
        key=lambda b: utc(b.timestamp),
    )
    prefix: list[SpotBar] = []
    for bar in selected:
        expected = start + len(prefix) * BAR
        if utc(bar.timestamp) != expected or not _valid(bar):
            return prefix, expected
        prefix.append(bar)
    expected = start + len(prefix) * BAR
    return prefix, expected if expected + BAR <= min(until, end) else None


def sweep_snapshot(day: date, candles: Sequence[SpotBar], now: datetime) -> SweepSnapshot:
    now = utc(now)
    result = SweepSnapshot(
        session=day, evaluated_at=now, status="WAITING", reason="Waiting for completed candles."
    )
    if day.year != 2026:
        result.status, result.reason = (
            "CALENDAR_UNVERIFIED",
            "Only the 2026 calendar is configured.",
        )
        return result
    if day.weekday() >= 5 or day in NSE_FO_CLOSED_2026:
        result.status, result.reason = "MARKET_CLOSED", "No regular NSE session on this date."
        return result
    previous = day - timedelta(days=1)
    while previous.weekday() >= 5 or previous in NSE_FO_CLOSED_2026:
        previous -= timedelta(days=1)
    result.previous_session = previous
    if previous.year != 2026:
        result.status, result.reason = (
            "CALENDAR_UNVERIFIED",
            "Previous session calendar unavailable.",
        )
        return result
    prior, gap = _prefix(candles, previous, min(now, session_time(previous, 15, 30)))
    if gap is not None or len(prior) != 75:
        result.status = "PREVIOUS_SESSION_INCOMPLETE"
        result.reason = (
            "Need all 75 bars of the previous regular session; older levels are not used."
        )
        result.missing_at = gap
        return result
    result.previous_high = max(b.high for b in prior)
    result.previous_low = min(b.low for b in prior)
    # Later gaps do not erase an already confirmed signal; expose the gap separately.
    current, gap = _prefix(candles, day, now)
    result.last_completed_at = utc(current[-1].timestamp) + BAR if current else None
    result.signal = first_sweep_signal(current, result.previous_high, result.previous_low)
    result.missing_at = gap
    if gap is not None:
        result.status, result.reason = "DATA_GAP", "Missing, duplicate or invalid completed candle."
    elif result.signal is not None:
        result.status, result.reason = (
            "SIGNAL",
            "Sweep reclaimed; CHOCH confirmed on a closed candle.",
        )
    elif now >= session_time(day, 14, 5):
        result.status, result.reason = (
            "NO_SIGNAL",
            "No eligible confirmation before the entry cutoff.",
        )
    else:
        result.status, result.reason = "WATCHING", "Waiting for a sweep and subsequent CHOCH."
    return result


async def load_sweep_snapshot(session: AsyncSession, day: date, now: datetime) -> SweepSnapshot:
    # Bounded query includes weekends/holidays. Exact previous date is enforced above.
    candles = list(
        await session.scalars(
            select(Candle)
            .join(Instrument, Candle.instrument_id == Instrument.id)
            .where(
                Instrument.symbol == "NIFTY",
                Candle.timeframe == "5m",
                Candle.source == "upstox",
                Candle.data_mode == "live",
                Candle.quality == "VALID",
                Candle.timestamp >= session_time(day - timedelta(days=14), 9, 15),
                Candle.timestamp < session_time(day, 15, 30),
                Candle.received_at <= utc(now),
            )
        )
    )
    return sweep_snapshot(day, candles, now)
