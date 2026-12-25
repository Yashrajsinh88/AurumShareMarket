from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.options import OptionChainCapture, OptionQuoteSnapshot, OrbPaperLog
from app.services.orb_paper import PaperResult, replay_orb, session_time


class PaperLogEntry(BaseModel):
    recorded_at: datetime
    result: PaperResult


async def load_paper_result(
    session: AsyncSession,
    day: date,
    now: datetime,
    *,
    units: int,
    round_trip_cost: Decimal | None,
    quote_window: timedelta,
) -> PaperResult:
    start, end = session_time(day, 9, 15), session_time(day, 15, 30)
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
                Candle.timestamp >= start,
                Candle.timestamp < end,
            )
        )
    )
    if day.weekday() >= 5 and not candles:
        return PaperResult(
            session=day, status="NO_SESSION_DATA", units=units, round_trip_cost=round_trip_cost
        )
    initial = replay_orb(
        day,
        candles,
        [],
        now,
        units=units,
        round_trip_cost=round_trip_cost,
        quote_window=quote_window,
    )
    if initial.signal_at is None:
        return initial
    session_captures = select(OptionChainCapture.id).where(
        OptionChainCapture.symbol == "NIFTY",
        OptionChainCapture.source == "upstox",
        OptionChainCapture.observed_at >= start,
        OptionChainCapture.observed_at < end,
        OptionChainCapture.observed_at <= now,
    )
    quotes = list(
        await session.scalars(
            select(OptionQuoteSnapshot)
            .join(OptionChainCapture)
            .where(
                OptionChainCapture.id.in_(session_captures),
                OptionChainCapture.observed_at >= initial.signal_at,
                OptionQuoteSnapshot.observed_at == OptionChainCapture.observed_at,
                OptionQuoteSnapshot.expiry == OptionChainCapture.expiry,
                OptionQuoteSnapshot.side == initial.side,
            )
        )
    )
    result = replay_orb(
        day,
        candles,
        quotes,
        now,
        units=units,
        round_trip_cost=round_trip_cost,
        quote_window=quote_window,
    )
    if (
        result.status == "SKIPPED_NO_ENTRY_QUOTE"
        and await session.scalar(session_captures.limit(1)) is None
    ):
        result.status = "SKIPPED_NO_SESSION_SNAPSHOTS"
    return result


async def append_paper_result(session: AsyncSession, result: PaperResult, now: datetime) -> bool:
    fingerprint = hashlib.sha256(result.model_dump_json().encode()).hexdigest()
    existing = await session.scalar(
        select(OrbPaperLog.id).where(
            OrbPaperLog.session == result.session,
            OrbPaperLog.fingerprint == fingerprint,
        )
    )
    if existing is not None:
        return False
    session.add(
        OrbPaperLog(
            session=result.session,
            recorded_at=now,
            fingerprint=fingerprint,
            result=result.model_dump(mode="json"),
        )
    )
    await session.commit()
    return True
