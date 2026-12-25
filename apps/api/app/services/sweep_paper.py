from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, cast

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.options import OptionChainCapture, OptionQuoteSnapshot, SweepPaperLog
from app.services.orb_paper import session_time, utc
from app.services.sweep_signal import SweepSnapshot

MINUTE = timedelta(minutes=1)
WINDOW = timedelta(minutes=2)
TERMINAL = {"CLOSED", "SKIPPED", "UNRESOLVED"}


class SweepPaperState(BaseModel):
    label: str = "Research only — observed REST quotes; exchange time unverified"
    snapshot: SweepSnapshot
    status: str = "PENDING"
    reason: str = "WAITING_FOR_ENTRY"
    first_seen: datetime
    contract: str | None = None
    expiry: date | None = None
    strike: Decimal | None = None
    units: int | None = None
    metadata: dict[str, Any] | None = None
    entry: dict[str, str] | None = None
    exit: dict[str, str] | None = None
    checked_until: datetime | None = None
    exit_due: datetime | None = None
    exit_observed_at: datetime | None = None
    metadata_observed_at: datetime | None = None
    exit_bar: dict[str, str] | None = None
    checked_minutes: list[dict[str, str]] = []
    brokerage_buy: Decimal = Decimal(20)
    brokerage_sell: Decimal = Decimal(20)
    mark: dict[str, str] | None = None
    unrealized_gross_pnl: Decimal | None = None
    unrealized_after_brokerage_pnl: Decimal | None = None
    gross_pnl: Decimal | None = None
    after_brokerage_pnl: Decimal | None = None
    net_pnl: Decimal | None = None
    cost_note: str = (
        "Taxes and additional slippage not modelled; net P&L unavailable. Bid/ask spread included."
    )


def _fill(quote: OptionQuoteSnapshot, price: Decimal) -> dict[str, str]:
    return {
        "quote_id": str(quote.id),
        "capture_id": str(quote.capture_id),
        "observed_at": utc(quote.observed_at).isoformat(),
        "price": str(price),
    }


def advance(
    state: SweepPaperState,
    quotes: list[OptionQuoteSnapshot],
    minutes: list[dict[str, str]],
    contracts: list[Any],
    now: datetime,
) -> SweepPaperState:
    result = state.model_copy(deep=True)
    if result.status in TERMINAL:
        return result
    now = utc(now)
    signal = result.snapshot.signal
    assert signal is not None
    day = result.snapshot.session
    cutoff = session_time(day, 15, 25)
    usable = sorted(
        (
            q
            for q in quotes
            if utc(q.observed_at) <= now
            and q.bid.is_finite()
            and q.ask.is_finite()
            and 0 < q.bid <= q.ask
        ),
        key=lambda q: (utc(q.observed_at), str(q.id)),
    )
    if result.entry is None:
        deadline = signal.confirmed_at + WINDOW
        if result.first_seen > deadline:
            result.status, result.reason = "SKIPPED", "SIGNAL_OBSERVED_TOO_LATE"
            return result
        if result.contract is None:
            strike = (signal.reference_close / 50).quantize(Decimal(1), rounding=ROUND_HALF_UP) * 50
            candidates = []
            for raw in contracts:
                try:
                    expiry = date.fromisoformat(str(raw["expiry"])[:10])
                    lot = Decimal(str(raw["lot_size"]))
                    if (
                        raw["instrument_type"] == signal.side
                        and expiry >= day
                        and Decimal(str(raw["strike_price"])) == strike
                        and lot > 0
                        and lot == lot.to_integral_value()
                        and str(raw["instrument_key"]).startswith("NSE_FO|")
                    ):
                        candidates.append((expiry, str(raw["instrument_key"]), int(lot), raw))
                except (KeyError, ValueError, TypeError, ArithmeticError):
                    continue
            if candidates:
                expiry, key, lot_units, raw = min(candidates, key=lambda c: (c[0], c[1]))
                result.expiry, result.contract, result.units, result.strike = (
                    expiry,
                    key,
                    lot_units,
                    strike,
                )
                result.metadata_observed_at = now
                result.metadata = {
                    k: raw[k]
                    for k in (
                        "instrument_key",
                        "instrument_type",
                        "expiry",
                        "strike_price",
                        "lot_size",
                    )
                }
        entry = next(
            (
                q
                for q in usable
                if q.contract_key == result.contract
                and q.expiry == result.expiry
                and q.strike == result.strike
                and q.side == signal.side
                and result.units is not None
                and q.ask_qty >= result.units
                and max(
                    result.first_seen,
                    signal.confirmed_at,
                    result.metadata_observed_at or result.first_seen,
                )
                <= utc(q.observed_at)
                <= deadline
            ),
            None,
        )
        if entry is None:
            if now > deadline:
                result.status = "SKIPPED"
                result.reason = (
                    "NO_VERIFIED_CONTRACT" if result.contract is None else "NO_USABLE_ENTRY_ASK"
                )
            return result
        result.entry = _fill(entry, entry.ask)
        result.status, result.reason = "OPEN", "ASK_FILL"
        result.checked_until = utc(entry.observed_at).replace(second=0, microsecond=0)
    assert (
        result.entry is not None and result.units is not None and result.checked_until is not None
    )
    result.mark = None
    result.unrealized_gross_pnl = None
    result.unrealized_after_brokerage_pnl = None
    marks = [
        q
        for q in usable
        if q.contract_key == result.contract
        and q.expiry == result.expiry
        and q.bid_qty >= result.units
        and now - WINDOW <= utc(q.observed_at)
        and utc(q.observed_at) >= utc(datetime.fromisoformat(result.entry["observed_at"]))
    ]
    if marks:
        mark = marks[-1]
        result.mark = _fill(mark, mark.bid)
        result.unrealized_gross_pnl = (mark.bid - Decimal(result.entry["price"])) * result.units
        result.unrealized_after_brokerage_pnl = (
            result.unrealized_gross_pnl - result.brokerage_buy - result.brokerage_sell
        )
    if result.exit_due is None:
        by_time: dict[datetime, dict[str, str]] = {}
        duplicate = set()
        for minute in minutes:
            stamp = utc(datetime.fromisoformat(minute["timestamp"]))
            if stamp in by_time:
                duplicate.add(stamp)
            by_time[stamp] = minute
        cursor = result.checked_until
        while cursor + MINUTE <= min(now, cutoff):
            bar = by_time.get(cursor)
            if bar is None or cursor in duplicate:
                result.reason = "MISSING_MINUTE"
                if now > cursor + MINUTE + WINDOW:
                    result.status = "UNRESOLVED"
                return result
            o, h, low, c = (Decimal(bar[k]) for k in ("open", "high", "low", "close"))
            if (
                not all(v.is_finite() and v > 0 for v in (o, h, low, c))
                or not low <= min(o, c) <= max(o, c) <= h
            ):
                result.status, result.reason = "UNRESOLVED", "INVALID_MINUTE"
                return result
            stop = low <= signal.spot_stop if signal.side == "CE" else h >= signal.spot_stop
            target = h >= signal.spot_target if signal.side == "CE" else low <= signal.spot_target
            partial = cursor < utc(datetime.fromisoformat(result.entry["observed_at"]))
            result.checked_minutes.append(bar)
            result.checked_until = cursor + MINUTE
            if stop or (target and not partial):
                result.exit_due = cursor + MINUTE
                result.reason = (
                    "SPOT_STOP_PARTIAL_ENTRY_BAR"
                    if stop and partial
                    else "SPOT_STOP"
                    if stop
                    else "SPOT_TARGET"
                )
                result.exit_bar = bar
                break
            cursor += MINUTE
        if result.exit_due is None and now >= cutoff:
            result.exit_due, result.reason = cutoff, "SESSION_END"
    if result.exit_due is not None:
        if result.exit_observed_at is None:
            result.exit_observed_at = now
        result.status = "EXIT_PENDING"
        deadline = min(result.exit_due + WINDOW, session_time(day, 15, 30))
        exit_quote = next(
            (
                q
                for q in usable
                if q.contract_key == result.contract
                and q.expiry == result.expiry
                and q.side == signal.side
                and q.bid_qty >= result.units
                and max(result.exit_due, result.exit_observed_at) <= utc(q.observed_at) <= deadline
                and utc(q.observed_at) > utc(datetime.fromisoformat(result.entry["observed_at"]))
            ),
            None,
        )
        if exit_quote:
            result.exit = _fill(exit_quote, exit_quote.bid)
            result.gross_pnl = (exit_quote.bid - Decimal(result.entry["price"])) * result.units
            result.after_brokerage_pnl = (
                result.gross_pnl - result.brokerage_buy - result.brokerage_sell
            )
            result.status = "CLOSED"
        elif now > deadline:
            result.status, result.reason = "UNRESOLVED", result.reason + ":NO_EXIT_BID"
    return result


async def latest(session: AsyncSession, day: date) -> SweepPaperLog | None:
    return cast(
        SweepPaperLog | None,
        await session.scalar(
            select(SweepPaperLog)
            .where(SweepPaperLog.session == day)
            .order_by(SweepPaperLog.sequence.desc())
            .limit(1)
        ),
    )


async def append(
    session: AsyncSession, state: SweepPaperState, now: datetime, previous: SweepPaperLog | None
) -> bool:
    payload = state.model_dump(mode="json")
    if previous is not None and previous.result == payload:
        return False
    session.add(
        SweepPaperLog(
            session=state.snapshot.session,
            sequence=previous.sequence + 1 if previous else 1,
            recorded_at=now,
            result=payload,
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return False
    return True


async def recorded_quotes(
    session: AsyncSession, day: date, now: datetime
) -> list[OptionQuoteSnapshot]:
    return list(
        await session.scalars(
            select(OptionQuoteSnapshot)
            .join(OptionChainCapture)
            .where(
                OptionChainCapture.symbol == "NIFTY",
                OptionChainCapture.source == "upstox",
                OptionChainCapture.observed_at >= session_time(day, 9, 15),
                OptionChainCapture.observed_at <= now,
                OptionQuoteSnapshot.observed_at == OptionChainCapture.observed_at,
                OptionQuoteSnapshot.expiry == OptionChainCapture.expiry,
            )
        )
    )


async def expire_overdue(session: AsyncSession, now: datetime, today: date) -> int:
    ranked = (
        select(SweepPaperLog.session.label("day"), func.max(SweepPaperLog.sequence).label("seq"))
        .where(SweepPaperLog.session < today)
        .group_by(SweepPaperLog.session)
        .subquery()
    )
    rows = list(
        await session.scalars(
            select(SweepPaperLog).join(
                ranked,
                (SweepPaperLog.session == ranked.c.day) & (SweepPaperLog.sequence == ranked.c.seq),
            )
        )
    )
    count = 0
    for row in rows:
        state = SweepPaperState.model_validate(row.result)
        if state.status not in TERMINAL:
            state.status = "UNRESOLVED" if state.entry else "SKIPPED"
            state.reason = "WORKER_MISSED_SESSION_END"
            count += int(await append(session, state, now, row))
    return count
