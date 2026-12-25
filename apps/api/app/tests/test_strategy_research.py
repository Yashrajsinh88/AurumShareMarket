from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.orb_paper import BAR, Signal, session_time
from app.services.strategy_research import SpotStrategy, _trade, run_spot_backtest


@pytest.mark.parametrize(
    ("side", "stop", "target", "gap_open"),
    [
        ("CE", Decimal(95), Decimal("107.5"), Decimal(90)),
        ("PE", Decimal(105), Decimal("92.5"), Decimal(110)),
    ],
)
def test_intraday_stop_gap_fills_at_first_observed_open(
    side: str, stop: Decimal, target: Decimal, gap_open: Decimal
) -> None:
    day = date(2026, 12, 10)
    opening = session_time(day, 9, 15)
    entry = NormalizedCandle(
        instrument="NIFTY",
        timeframe=Timeframe.M5,
        timestamp=opening,
        open=Decimal(100),
        high=Decimal(101),
        low=Decimal(99),
        close=Decimal(100),
        source="upstox",
        received_at=opening + BAR,
        latency_ms=0,
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.VALID,
        data_mode=DataMode.LIVE,
    )
    gap = entry.model_copy(
        update={
            "timestamp": opening + BAR,
            "open": gap_open,
            "high": gap_open + Decimal(1),
            "low": gap_open - Decimal(1),
            "close": gap_open,
        }
    )
    result = _trade(day, [entry, gap], Signal(side, opening, stop, target), Decimal(2))
    assert result.exit == gap_open
    assert result.exit_reason == "Gap stop"
    assert result.after_cost_r < Decimal(-1)


def test_sweep_requires_immediately_preceding_complete_trading_session() -> None:
    width = timedelta(minutes=15)

    def session(day: date) -> list[NormalizedCandle]:
        opening = session_time(day, 9, 15)
        return [
            NormalizedCandle(
                instrument="NIFTY",
                timeframe=Timeframe.M15,
                timestamp=opening + index * width,
                open=Decimal(100),
                high=Decimal(101),
                low=Decimal(99),
                close=Decimal(100),
                source="upstox",
                received_at=opening + (index + 1) * width,
                latency_ms=0,
                freshness=Freshness.HISTORICAL,
                quality=DataQuality.VALID,
                data_mode=DataMode.LIVE,
            )
            for index in range(25)
        ]

    prior = session(date(2026, 12, 7))
    current = session(date(2026, 12, 9))
    current[6] = current[6].model_copy(update={"high": Decimal(103)})
    current[8] = current[8].model_copy(update={"low": Decimal(95)})
    missing = run_spot_backtest(
        "nifty-sweep",
        date(2026, 12, 9),
        date(2026, 12, 9),
        Decimal(2),
        [*prior, *current],
        Timeframe.M15,
    )
    assert missing.trades == []
    holiday = run_spot_backtest(
        "nifty-sweep",
        date(2026, 12, 9),
        date(2026, 12, 9),
        Decimal(2),
        [*prior, *current],
        Timeframe.M15,
        known_closed_days=frozenset({date(2026, 12, 8)}),
    )
    assert len(holiday.trades) == 1
    incomplete = run_spot_backtest(
        "nifty-sweep",
        date(2026, 12, 9),
        date(2026, 12, 9),
        Decimal(2),
        [*prior, *session(date(2026, 12, 8))[:-1], *current],
        Timeframe.M15,
    )
    assert incomplete.trades == []


def test_orb_backtest_skips_incomplete_day_and_charges_friction() -> None:
    day = date(2026, 12, 10)
    start = session_time(day, 9, 15)
    bars = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=Timeframe.M5,
            timestamp=start + i * BAR,
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            volume=None,
            source="upstox",
            received_at=start + (i + 1) * BAR,
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for i in range(75)
    ]
    bars[14] = bars[14].model_copy(update={"close": Decimal(102), "high": Decimal(102)})
    bars[15] = bars[15].model_copy(
        update={"open": Decimal(102), "high": Decimal(110), "low": Decimal(95)}
    )
    following = bars[0].model_copy(update={"timestamp": start + timedelta(days=1)})
    report = run_spot_backtest(
        "nifty-orb", day, day + timedelta(days=1), Decimal(2), [*bars, following]
    )
    assert report.complete_sessions == 1 and report.incomplete_sessions == 1
    assert report.win_rate == 0 and report.max_drawdown_r is not None and report.max_drawdown_r > 1
    assert report.winning_trades == 0 and report.losing_trades == 1
    assert report.max_consecutive_losses == 1
    assert report.stop_hits == 1 and report.target_hits == 0
    assert report.median_r == report.average_r
    assert report.profit_factor == 0
    (trade,) = report.trades
    assert trade.entry_at == bars[15].timestamp
    assert trade.exit_reason == "Stop" and trade.exit == trade.stop
    assert trade.after_cost_r < -1
    assert trade.equity_r == report.total_r


@pytest.mark.parametrize("timeframe,count", [(Timeframe.M15, 25), (Timeframe.M30, 13)])
def test_sweep_uses_complete_provider_bars_at_selected_timeframe(
    timeframe: Timeframe, count: int
) -> None:
    previous = date(2026, 12, 9)
    current = date(2026, 12, 10)
    width = timedelta(minutes=15 if timeframe is Timeframe.M15 else 30)

    def bars_for(day: date) -> list[NormalizedCandle]:
        start = session_time(day, 9, 15)
        return [
            NormalizedCandle(
                instrument="NIFTY",
                timeframe=timeframe,
                timestamp=start + index * width,
                open=Decimal(100),
                high=Decimal(101),
                low=Decimal(99),
                close=Decimal(100),
                source="upstox",
                received_at=start + (index + 1) * width,
                latency_ms=0,
                freshness=Freshness.HISTORICAL,
                quality=DataQuality.VALID,
                data_mode=DataMode.LIVE,
            )
            for index in range(count)
        ]

    prior, today = bars_for(previous), bars_for(current)
    today[6] = today[6].model_copy(update={"high": Decimal(103)})
    today[8] = today[8].model_copy(update={"low": Decimal(95)})
    report = run_spot_backtest(
        "nifty-sweep", current, current, Decimal(2), [*prior, *today], timeframe
    )
    assert report.timeframe is timeframe
    assert report.complete_sessions == 1 and report.incomplete_sessions == 0
    assert len(report.trades) == 1
    assert report.trades[0].direction == "DOWN"
    assert report.trades[0].exit_reason == "Target"
    incomplete = run_spot_backtest(
        "nifty-sweep", current, current, Decimal(2), [*prior, *today[:-1]], timeframe
    )
    assert incomplete.complete_sessions == 0 and incomplete.incomplete_sessions == 1


def test_daily_swing_uses_prior_high_and_next_session_open() -> None:
    calendar = [date(2026, 8, 3) + timedelta(days=i) for i in range(100)]
    days = [day for day in calendar if day.weekday() < 5][:52]
    rows = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=Timeframe.D1,
            timestamp=session_time(day, 0, 0),
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            source="upstox",
            received_at=session_time(day, 15, 30),
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for day in days
    ]
    rows[50] = rows[50].model_copy(update={"high": Decimal(104), "close": Decimal(103)})
    rows[51] = rows[51].model_copy(
        update={
            "open": Decimal(103),
            "high": Decimal(110),
            "low": Decimal(100),
            "close": Decimal(109),
        }
    )
    report = run_spot_backtest(
        "nifty-swing-breakout", days[50], days[51], Decimal(2), rows, Timeframe.D1
    )
    assert report.complete_sessions == 2
    assert len(report.trades) == 1
    assert report.trades[0].session == days[51]
    assert report.trades[0].entry == Decimal(103)
    assert report.trades[0].exit_reason == "Target"

    next_day = days[51] + timedelta(days=3 if days[51].weekday() == 4 else 1)
    gap_rows = [*rows]
    gap_rows[51] = rows[51].model_copy(
        update={"high": Decimal(104), "low": Decimal(100), "close": Decimal(103)}
    )
    gap_rows.append(
        rows[51].model_copy(
            update={
                "timestamp": session_time(next_day, 0, 0),
                "received_at": session_time(next_day, 15, 30),
                "open": Decimal(90),
                "high": Decimal(94),
                "low": Decimal(88),
                "close": Decimal(90),
            }
        )
    )
    gap_report = run_spot_backtest(
        "nifty-swing-breakout", days[50], next_day, Decimal(2), gap_rows, Timeframe.D1
    )
    assert gap_report.trades[0].exit_reason == "Gap stop"
    assert gap_report.trades[0].exit == Decimal(90)
    assert gap_report.stop_hits == 1


@pytest.mark.parametrize("frame,count", [(Timeframe.M15, 25), (Timeframe.M30, 13)])
def test_orb_opening_range_variants_use_selected_intraday_bars(
    frame: Timeframe, count: int
) -> None:
    day = date(2026, 12, 10)
    width = timedelta(minutes=15 if frame is Timeframe.M15 else 30)
    rows = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=frame,
            timestamp=session_time(day, 9, 15) + index * width,
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            source="upstox",
            received_at=session_time(day, 15, 30),
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for index in range(count)
    ]
    rows[6] = rows[6].model_copy(update={"high": Decimal(102), "close": Decimal(102)})
    rows[7] = rows[7].model_copy(
        update={
            "open": Decimal(102),
            "high": Decimal(106),
            "low": Decimal(101),
            "close": Decimal(105),
        }
    )
    report = run_spot_backtest("nifty-orb", day, day, Decimal(2), rows, frame)
    assert report.complete_sessions == 1
    assert len(report.trades) == 1
    assert report.trades[0].entry_at == rows[7].timestamp
    assert report.trades[0].exit_reason == "Target"
    assert "opening range" in report.variant


@pytest.mark.parametrize("strategy", ["nifty-orb", "nifty-sweep"])
def test_daily_range_variants_are_named_and_executable(strategy: SpotStrategy) -> None:
    calendar = [date(2026, 8, 3) + timedelta(days=i) for i in range(30)]
    days = [day for day in calendar if day.weekday() < 5][:16]
    rows = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=Timeframe.D1,
            timestamp=session_time(day, 0, 0),
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            source="upstox",
            received_at=session_time(day, 15, 30),
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for day in days
    ]
    if strategy == "nifty-orb":
        rows[14] = rows[14].model_copy(update={"high": Decimal(104), "close": Decimal(103)})
        rows[15] = rows[15].model_copy(
            update={
                "open": Decimal(103),
                "high": Decimal(110),
                "low": Decimal(101),
                "close": Decimal(109),
            }
        )
    else:
        rows[14] = rows[14].model_copy(update={"high": Decimal(103)})
        rows[15] = rows[15].model_copy(update={"low": Decimal(95), "close": Decimal(96)})
    report = run_spot_backtest(strategy, days[14], days[15], Decimal(2), rows, Timeframe.D1)
    assert report.timeframe is Timeframe.D1
    assert len(report.trades) == 1
    if strategy == "nifty-orb":
        assert "Daily prior-session" in report.variant
    else:
        assert "sweep" in report.variant


def test_swing_intraday_execution_uses_daily_signal_and_complete_30m_session() -> None:
    calendar = [date(2026, 8, 3) + timedelta(days=i) for i in range(100)]
    days = [day for day in calendar if day.weekday() < 5][:52]
    daily = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=Timeframe.D1,
            timestamp=session_time(day, 0, 0),
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            source="upstox",
            received_at=session_time(day, 15, 30),
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for day in days
    ]
    daily[50] = daily[50].model_copy(update={"high": Decimal(104), "close": Decimal(103)})
    entry_day = days[51]
    intraday = [
        NormalizedCandle(
            instrument="NIFTY",
            timeframe=Timeframe.M30,
            timestamp=session_time(entry_day, 9, 15) + index * timedelta(minutes=30),
            open=Decimal(103),
            high=Decimal(104),
            low=Decimal(102),
            close=Decimal(103),
            source="upstox",
            received_at=session_time(entry_day, 15, 30),
            latency_ms=0,
            freshness=Freshness.HISTORICAL,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
        for index in range(13)
    ]
    intraday[0] = intraday[0].model_copy(update={"high": Decimal(110), "close": Decimal(109)})
    report = run_spot_backtest(
        "nifty-swing-breakout",
        days[50],
        entry_day,
        Decimal(2),
        intraday,
        Timeframe.M30,
        daily,
    )
    assert report.complete_sessions == 1
    assert len(report.trades) == 1
    assert report.trades[0].exit_reason == "Target"
    assert "1D signal + 30m execution" in report.source
