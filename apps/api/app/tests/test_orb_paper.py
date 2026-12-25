from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.market_data import Candle
from app.models.options import OptionQuoteSnapshot, OrbPaperLog
from app.services.orb_journal import append_paper_result
from app.services.orb_paper import BAR, replay_orb, session_time

DAY = date(2026, 12, 14)
START = session_time(DAY, 9, 15)
ENTRY = START + 15 * BAR
EXIT = START + 16 * BAR


def candles() -> list[Candle]:
    bars = [
        Candle(
            timestamp=START + i * BAR,
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
        )
        for i in range(16)
    ]
    bars[14].close = bars[14].high = Decimal(102)
    bars[15].open, bars[15].high, bars[15].low = Decimal(102), Decimal(107), Decimal(99)
    return bars


def quote(
    minutes: int, bid: int, ask: int, contract: str = "NSE_FO|100", size: int = 100
) -> OptionQuoteSnapshot:
    return OptionQuoteSnapshot(
        capture_id=uuid4(),
        contract_key=contract,
        observed_at=ENTRY + timedelta(minutes=minutes),
        expiry=DAY,
        strike=Decimal(100),
        side="CE",
        spot=Decimal(102),
        bid=Decimal(bid),
        ask=Decimal(ask),
        bid_qty=size,
        ask_qty=size,
    )


def test_replay_uses_first_eligible_ask_and_same_contract_bid_after_stop() -> None:
    entry = quote(0, 18, 20)
    exit_quote = quote(5, 16, 19)
    result = replay_orb(
        DAY,
        candles(),
        [quote(-1, 1, 2), entry, quote(4, 29, 30), quote(5, 30, 32, "NSE_FO|200"), exit_quote],
        EXIT + BAR,
        units=10,
        round_trip_cost=Decimal(7),
        quote_window=timedelta(minutes=2),
    )
    assert result.status == "CLOSED"
    assert result.exit_reason == "SPOT_STOP"
    assert result.entry and result.entry.price == Decimal(20)
    assert result.exit and result.exit.price == Decimal(16)
    assert result.gross_pnl == Decimal(-40)
    assert result.net_pnl == Decimal(-47)


def test_replay_leaves_exit_unresolved_without_usable_bid() -> None:
    result = replay_orb(
        DAY,
        candles(),
        [quote(0, 18, 20), quote(5, 16, 18, size=1), quote(8, 16, 18)],
        EXIT + BAR,
        units=10,
        round_trip_cost=None,
        quote_window=timedelta(minutes=2),
    )
    assert result.status == "UNRESOLVED_NO_EXIT_QUOTE"
    assert result.exit is None and result.gross_pnl is None and result.net_pnl is None


def test_replay_skips_entry_without_quote_in_window() -> None:
    result = replay_orb(
        DAY,
        candles(),
        [quote(3, 18, 20)],
        EXIT + BAR,
        units=10,
        round_trip_cost=None,
        quote_window=timedelta(minutes=2),
    )
    assert result.status == "SKIPPED_NO_ENTRY_QUOTE"
    assert result.entry is None


def test_session_exit_uses_fresh_bid_only_after_square_off() -> None:
    bars = candles()
    for item in bars[15:]:
        item.low, item.high = Decimal(101), Decimal(103)
    bars.extend(
        Candle(
            timestamp=START + i * BAR,
            open=Decimal(102),
            high=Decimal(103),
            low=Decimal(101),
            close=Decimal(102),
        )
        for i in range(16, 74)
    )
    timely = quote(0, 24, 26)
    timely.observed_at = session_time(DAY, 15, 29)
    early = quote(0, 80, 82)
    early.observed_at = session_time(DAY, 15, 27)
    result = replay_orb(
        DAY,
        bars,
        [quote(0, 18, 20), early, timely],
        session_time(DAY, 15, 35),
        units=1,
        round_trip_cost=None,
        quote_window=timedelta(minutes=2),
    )
    assert result.status == "CLOSED"
    assert result.exit_reason == "SESSION_CUTOFF"
    assert result.gross_pnl == Decimal(4)
    assert result.net_pnl is None


@pytest.mark.asyncio
async def test_paper_journal_deduplicates_retries_and_preserves_changes(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    entry = quote(0, 18, 20)
    window = timedelta(minutes=2)
    opened = replay_orb(
        DAY, candles(), [entry], EXIT, units=1, round_trip_cost=Decimal(40), quote_window=window
    )
    closed = replay_orb(
        DAY,
        candles(),
        [entry, quote(5, 16, 19)],
        EXIT + BAR,
        units=1,
        round_trip_cost=Decimal(40),
        quote_window=window,
    )
    async with session_factory() as session:
        assert await append_paper_result(session, opened, EXIT)
        assert not await append_paper_result(session, opened, EXIT + timedelta(seconds=30))
        assert await append_paper_result(session, closed, EXIT + BAR)
        rows = list(await session.scalars(select(OrbPaperLog).order_by(OrbPaperLog.recorded_at)))
    assert len(rows) == 2
    assert rows[0].result["exit"] is None
    assert rows[1].result["net_pnl"] == "-44"
