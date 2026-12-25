from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Protocol
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.models.market_data import Candle
from app.models.options import OptionQuoteSnapshot

IST = ZoneInfo("Asia/Kolkata")
BAR = timedelta(minutes=5)


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def session_time(day: date, hour: int, minute: int) -> datetime:
    return datetime.combine(day, time(hour, minute), IST).astimezone(UTC)


class PaperFill(BaseModel):
    observed_at: datetime
    price: Decimal
    capture_id: str


class PaperResult(BaseModel):
    session: date
    status: str = "WAITING_FOR_OPENING_RANGE"
    range_high: Decimal | None = None
    range_low: Decimal | None = None
    signal_at: datetime | None = None
    side: str | None = None
    contract: str | None = None
    expiry: date | None = None
    strike: Decimal | None = None
    spot_stop: Decimal | None = None
    spot_target: Decimal | None = None
    entry: PaperFill | None = None
    exit: PaperFill | None = None
    exit_reason: str | None = None
    gross_pnl: Decimal | None = None
    net_pnl: Decimal | None = None
    units: int
    round_trip_cost: Decimal | None


@dataclass(frozen=True)
class Signal:
    side: str
    at: datetime
    stop: Decimal
    target: Decimal


class SpotBar(Protocol):
    @property
    def timestamp(self) -> datetime: ...
    @property
    def open(self) -> Decimal: ...
    @property
    def high(self) -> Decimal: ...
    @property
    def low(self) -> Decimal: ...
    @property
    def close(self) -> Decimal: ...


def atr_at(bars: Sequence[SpotBar], index: int, period: int = 14) -> Decimal:
    if period < 1 or index < period:
        raise ValueError("ATR requires the requested number of preceding bars")
    ranges = [
        max(item.high - item.low, abs(item.high - prior.close), abs(item.low - prior.close))
        for prior, item in zip(
            bars[index - period : index], bars[index - period + 1 : index + 1], strict=True
        )
    ]
    return sum(ranges, Decimal(0)) / len(ranges)


def make_signal(next_bar: SpotBar, direction: int, stop: Decimal, atr: Decimal) -> Signal | None:
    risk = direction * (next_bar.open - stop)
    if risk > 0 and Decimal("0.2") * atr <= risk <= 2 * atr:
        return Signal(
            "CE" if direction == 1 else "PE",
            utc(next_bar.timestamp),
            stop,
            next_bar.open + direction * Decimal("1.5") * risk,
        )
    return None


def orb_signal(
    bars: Sequence[SpotBar], high: Decimal, low: Decimal, cutoff: datetime
) -> Signal | None:
    for index in range(14, len(bars) - 1):
        bar, previous, next_bar = bars[index], bars[index - 1], bars[index + 1]
        if utc(bar.timestamp) > cutoff:
            break
        if bar.close > high >= previous.close:
            direction = 1
        elif bar.close < low <= previous.close:
            direction = -1
        else:
            continue
        atr = atr_at(bars, index)
        signal = make_signal(next_bar, direction, bar.close - direction * atr, atr)
        if signal is not None:
            return signal
    return None


def replay_orb(
    day: date,
    candles: list[Candle],
    quotes: list[OptionQuoteSnapshot],
    now: datetime,
    *,
    units: int,
    round_trip_cost: Decimal | None,
    quote_window: timedelta,
) -> PaperResult:
    """Replay one session from completed spot bars and subsequent observed option quotes."""
    result = PaperResult(session=day, units=units, round_trip_cost=round_trip_cost)
    start, end = session_time(day, 9, 15), session_time(day, 15, 30)
    square_off = session_time(day, 15, 28)
    now = utc(now)
    bars = sorted(
        (
            bar
            for bar in candles
            if start <= utc(bar.timestamp) < end and utc(bar.timestamp) + BAR <= now
        ),
        key=lambda bar: utc(bar.timestamp),
    )
    first_gap = next(
        (i for i, bar in enumerate(bars) if utc(bar.timestamp) != start + i * BAR), len(bars)
    )
    prefix = bars[:first_gap]
    if len(prefix) < 6:
        if now >= start + 6 * BAR:
            result.status = "MISSING_OPENING_CANDLES"
        return result
    result.range_high = max(bar.high for bar in prefix[:6])
    result.range_low = min(bar.low for bar in prefix[:6])
    cutoff = session_time(day, 14, 0)
    signal = orb_signal(prefix, result.range_high, result.range_low, cutoff)
    if signal is None:
        if now >= cutoff + 2 * BAR:
            result.status = (
                "NO_SIGNAL" if len(prefix) >= (cutoff - start) // BAR + 2 else "CANDLE_GAP"
            )
        else:
            result.status = "WATCHING_BREAKOUT"
        return result
    result.signal_at, result.side = signal.at, signal.side
    result.spot_stop, result.spot_target = signal.stop, signal.target
    usable = sorted(
        (
            quote
            for quote in quotes
            if signal.at <= utc(quote.observed_at) <= now
            and utc(quote.observed_at) < end
            and quote.expiry >= day
            and 0 < quote.bid <= quote.ask
        ),
        key=lambda quote: (utc(quote.observed_at), str(quote.capture_id), quote.contract_key),
    )
    entry_deadline = signal.at + quote_window
    candidates = [
        quote
        for quote in usable
        if utc(quote.observed_at) <= entry_deadline
        and quote.side == signal.side
        and quote.ask_qty >= units
    ]
    if not candidates:
        result.status = (
            "WAITING_FOR_ENTRY_QUOTE" if now <= entry_deadline else "SKIPPED_NO_ENTRY_QUOTE"
        )
        return result
    first = candidates[0]
    entry = min(
        (quote for quote in candidates if quote.capture_id == first.capture_id),
        key=lambda quote: (
            abs(quote.strike - quote.spot),
            quote.ask - quote.bid,
            quote.contract_key,
        ),
    )
    result.status = "OPEN"
    result.contract, result.expiry, result.strike = entry.contract_key, entry.expiry, entry.strike
    result.entry = PaperFill(
        observed_at=utc(entry.observed_at), price=entry.ask, capture_id=str(entry.capture_id)
    )
    exit_at, reason = square_off, "SESSION_CUTOFF"
    for bar in prefix:
        opened = utc(bar.timestamp)
        closed = opened + BAR
        if closed <= utc(entry.observed_at) or closed > square_off:
            continue
        partial = opened < utc(entry.observed_at)
        stop_hit = bar.low <= signal.stop if signal.side == "CE" else bar.high >= signal.stop
        target_hit = bar.high >= signal.target if signal.side == "CE" else bar.low <= signal.target
        if stop_hit:
            exit_at, reason = closed, "SPOT_STOP_ENTRY_BAR" if partial else "SPOT_STOP"
            break
        if target_hit and not partial:
            exit_at, reason = closed, "SPOT_TARGET"
            break
    if now < exit_at:
        return result
    result.exit_reason = reason
    if reason == "SESSION_CUTOFF" and len(prefix) < (square_off - start) // BAR:
        result.status = "OPEN_CANDLE_GAP"
        return result
    deadline = min(exit_at + quote_window, end)
    exit_quote = next(
        (
            quote
            for quote in usable
            if quote.contract_key == entry.contract_key
            and quote.capture_id != entry.capture_id
            and quote.bid_qty >= units
            and exit_at <= utc(quote.observed_at) <= deadline
        ),
        None,
    )
    if exit_quote is None:
        result.status = "WAITING_FOR_EXIT_QUOTE" if now <= deadline else "UNRESOLVED_NO_EXIT_QUOTE"
        return result
    result.exit = PaperFill(
        observed_at=utc(exit_quote.observed_at),
        price=exit_quote.bid,
        capture_id=str(exit_quote.capture_id),
    )
    result.status = "CLOSED"
    result.gross_pnl = (exit_quote.bid - entry.ask) * units
    if round_trip_cost is not None:
        result.net_pnl = result.gross_pnl - round_trip_cost
    return result
