from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from research_india_strategies import Bar, evaluate, parse_bar, sessions, simulate

IST = ZoneInfo("Asia/Kolkata")


def make_day(day: int, count: int = 75) -> list[Bar]:
    start = datetime(2026, 12, day, 9, 15, tzinfo=IST)
    return [
        Bar(start + timedelta(minutes=5 * index), 100, 101, 99, 100)
        for index in range(count)
    ]


def test_ambiguous_bar_hits_stop_before_target() -> None:
    bars = make_day(10)
    bars[15] = Bar(bars[15].time, 100, 102, 98, 100)
    trade = simulate("test", bars, 14, 1, 99)
    assert trade is not None
    assert trade.exit_reason == "stop"
    assert trade.gross_r == -1


def test_missing_session_candle_is_not_treated_as_complete() -> None:
    complete = make_day(10)
    missing = make_day(11)
    missing.pop(20)
    assert [day for day, _ in sessions(complete + missing)] == [complete[0].day]


def test_rejects_bad_vendor_ohlc() -> None:
    with pytest.raises(ValueError, match="Invalid Upstox OHLC"):
        parse_bar(["2026-12-10T09:15:00+05:30", 100, 99, 98, 100, 0])


def test_short_history_reports_insufficient_data() -> None:
    report = evaluate(make_day(10))
    assert report["status"] == "INSUFFICIENT_DATA"
    assert report["complete_sessions"] == 1
