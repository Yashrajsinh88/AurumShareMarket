from datetime import date, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.options import sweep_signal
from app.core.config import Settings
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.user import User
from app.services.orb_paper import BAR, session_time
from app.services.sweep_signal import first_sweep_signal, load_sweep_snapshot, sweep_snapshot

DAY = date(2026, 12, 14)
PREVIOUS = date(2026, 12, 11)
START = session_time(DAY, 9, 15)
D = Decimal


def bars(day: date, count: int = 75, *, prior: bool = False) -> list[Candle]:
    start = session_time(day, 9, 15)
    return [
        Candle(
            timestamp=start + i * BAR,
            received_at=start + (i + 1) * BAR,
            open=D(100),
            high=D(110 if prior else 102),
            low=D(90 if prior else 98),
            close=D(100),
            timeframe="5m",
            source="upstox",
            data_mode="live",
            quality="VALID",
            freshness="FRESH",
            latency_ms=0,
        )
        for i in range(count)
    ]


def setup(*, bearish: bool = False) -> list[Candle]:
    current = bars(DAY)
    current[10].high = D(105)
    current[14].low, current[14].close = D(89), D(95)
    current[15].high, current[15].close = D(107), D(106)
    if bearish:
        for bar in current:
            bar.open, bar.close = 200 - bar.open, 200 - bar.close
            bar.high, bar.low = 200 - bar.low, 200 - bar.high
    return current


@pytest.mark.parametrize("bearish", [False, True])
def test_fixed_rules_and_completed_prefix_invariance(bearish: bool) -> None:
    current = setup(bearish=bearish)
    signal = first_sweep_signal(current, D(110), D(90))
    assert signal is not None
    assert signal == first_sweep_signal(current[:16], D(110), D(90))
    assert first_sweep_signal(current[:15], D(110), D(90)) is None
    assert signal.side == ("PE" if bearish else "CE")
    assert signal.confirmed_at == START + 16 * BAR
    assert signal.sweep_at == START + 15 * BAR
    assert signal.atr == D(76) / 14
    direction = -1 if bearish else 1
    assert signal.spot_stop == signal.reference_close - direction * signal.atr
    assert signal.spot_target == signal.reference_close + direction * D("1.5") * signal.atr
    # An extreme future candle must not affect the historical signal.
    current[30].high = D(10000)
    assert first_sweep_signal(current, D(110), D(90)) == signal


def test_unfinished_confirmation_never_signals() -> None:
    data = bars(PREVIOUS, prior=True) + setup()
    assert sweep_snapshot(DAY, data, START + 16 * BAR - timedelta(seconds=1)).signal is None
    assert sweep_snapshot(DAY, data, START + 16 * BAR).status == "SIGNAL"


def test_no_pivot_confirmed_before_sweep_means_no_signal() -> None:
    current = setup()
    current[10].high = D(102)
    # This high becomes a pivot only after the sweep; it is ineligible.
    current[13].high = D(105)
    assert first_sweep_signal(current, D(110), D(90)) is None


def test_confirmation_must_be_within_three_bars() -> None:
    current = setup()
    current[15].high, current[15].close = D(102), D(100)
    current[18].high, current[18].close = D(107), D(106)
    assert first_sweep_signal(current, D(110), D(90)) is None


def test_confirmation_on_entry_cutoff_is_allowed_but_later_is_not() -> None:
    current = bars(DAY)
    current[52].high = D(105)
    current[56].low, current[56].close = D(89), D(95)
    current[57].high, current[57].close = D(107), D(106)
    signal = first_sweep_signal(current, D(110), D(90))
    assert signal and signal.confirmed_at == session_time(DAY, 14, 5)
    current[57].high, current[57].close = D(102), D(100)
    current[58].high, current[58].close = D(107), D(106)
    assert first_sweep_signal(current, D(110), D(90)) is None


def test_earliest_confirmation_beats_older_sweep_with_later_confirmation() -> None:
    current = setup()
    # Long candidate at 14 confirms at 17; short candidate at 15 confirms at 16.
    current[10].low = D(94)
    current[15].high, current[15].low, current[15].close = D(111), D(98), D(100)
    current[16].low, current[16].close = D(92), D(93)
    current[17].high, current[17].close = D(107), D(106)
    signal = first_sweep_signal(current, D(110), D(90))
    assert signal and signal.side == "PE" and signal.confirmed_at == START + 17 * BAR


@pytest.mark.parametrize("count", [0, 74])
def test_missing_prior_session_never_uses_older_day(count: int) -> None:
    data = bars(date(2026, 12, 10), prior=True) + bars(PREVIOUS, count, prior=True) + setup()
    result = sweep_snapshot(DAY, data, START + 16 * BAR)
    assert result.status == "PREVIOUS_SESSION_INCOMPLETE"
    assert result.signal is None and result.previous_high is None


@pytest.mark.parametrize("damage", ["missing", "duplicate", "invalid", "nan"])
def test_bad_current_data_blocks_signal(damage: str) -> None:
    current = setup()
    if damage == "missing":
        current.pop(4)
    elif damage == "duplicate":
        current.insert(4, current[4])
    elif damage == "invalid":
        current[4].low = D(150)
    else:
        current[4].high = D("NaN")
    result = sweep_snapshot(DAY, bars(PREVIOUS, prior=True) + current, START + 16 * BAR)
    assert result.status == "DATA_GAP" and result.signal is None


def test_later_gap_does_not_erase_confirmed_signal() -> None:
    current = setup()
    current.pop(20)
    result = sweep_snapshot(DAY, bars(PREVIOUS, prior=True) + current, START + 25 * BAR)
    assert result.status == "DATA_GAP" and result.signal is not None
    assert result.missing_at == START + 20 * BAR
    assert result.execution_status == "NOT_EXECUTED"


def test_holiday_skipped_but_missing_weekday_not_skipped() -> None:
    day = date(2026, 12, 28)
    previous = date(2026, 12, 24)
    result = sweep_snapshot(day, bars(previous, prior=True), session_time(day, 9, 15))
    assert result.previous_session == previous and result.status == "WATCHING"
    result = sweep_snapshot(DAY, bars(date(2026, 12, 10), prior=True), START)
    assert result.previous_session == PREVIOUS and result.status == "PREVIOUS_SESSION_INCOMPLETE"


@pytest.mark.parametrize(
    "day,status",
    [
        (date(2026, 12, 25), "MARKET_CLOSED"),
        (date(2026, 12, 12), "MARKET_CLOSED"),
        (date(2027, 1, 4), "CALENDAR_UNVERIFIED"),
        (date(2026, 1, 1), "CALENDAR_UNVERIFIED"),
    ],
)
def test_unsupported_sessions_are_explicit(day: date, status: str) -> None:
    assert sweep_snapshot(day, [], session_time(day, 16, 0)).status == status


def test_complete_session_without_setup_reports_no_signal() -> None:
    result = sweep_snapshot(DAY, bars(PREVIOUS, prior=True) + bars(DAY), session_time(DAY, 15, 30))
    assert result.status == "NO_SIGNAL" and result.signal is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("data_mode", "demo"),
        ("source", "demo"),
        ("quality", "INVALID"),
        ("timeframe", "1m"),
        ("received_at", START + 100 * BAR),
        ("none", ""),
    ],
)
async def test_loader_filters_untrusted_and_not_yet_received_candles(
    session_factory: async_sessionmaker[AsyncSession], field: str, value: object
) -> None:
    async with session_factory() as session:
        instrument = Instrument(
            id=uuid4(),
            symbol="NIFTY",
            display_name="NIFTY 50",
            market="INDIA",
            asset_class="INDEX",
            currency="INR",
            timezone="Asia/Kolkata",
            tick_size=D("0.05"),
            analysis_profile="index",
        )
        session.add(instrument)
        data = bars(PREVIOUS, prior=True) + setup()
        for bar in data:
            bar.instrument_id = instrument.id
        if field != "none":
            setattr(data[75 + 4], field, value)
        session.add_all(data)
        await session.commit()
        result = await load_sweep_snapshot(session, DAY, START + 16 * BAR)
        assert result.status == ("SIGNAL" if field == "none" else "DATA_GAP")


async def test_endpoint_blocks_demo_and_future_dates() -> None:
    for mode, day, expected in [("demo", DAY, 503), ("live", date(2099, 1, 1), 422)]:
        with pytest.raises(HTTPException) as error:
            await sweep_signal(
                cast(AsyncSession, None),
                Settings(
                    _env_file=None,
                    data_mode=mode,
                    live_provider_enabled=True,
                    live_provider_name="upstox",
                    upstox_access_token=SecretStr("test-only"),
                    upstox_symbol_map={"NIFTY": "NSE_INDEX|Nifty 50"},
                ),
                cast(User, None),
                day,
            )
        assert error.value.status_code == expected
