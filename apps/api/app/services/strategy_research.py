from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import DataMode, DataQuality, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.orb_paper import (
    IST,
    Signal,
    atr_at,
    make_signal,
    orb_signal,
    session_time,
    utc,
)

SpotStrategy = Literal["nifty-orb", "nifty-sweep", "nifty-swing-breakout"]
ZERO = Decimal(0)


class SpotTrade(BaseModel):
    session: date
    entry_at: datetime
    direction: Literal["UP", "DOWN"]
    entry: Decimal
    stop: Decimal
    target: Decimal
    exit: Decimal
    exit_reason: str
    after_cost_r: Decimal
    equity_r: Decimal = ZERO


class SpotBacktest(BaseModel):
    strategy: SpotStrategy
    timeframe: Timeframe
    variant: str
    start: date
    end: date
    source: str
    cost_points: Decimal
    complete_sessions: int
    incomplete_sessions: int
    weekdays_without_candles: int
    average_r: Decimal | None
    win_rate: Decimal | None
    total_r: Decimal
    max_drawdown_r: Decimal | None
    median_r: Decimal | None
    profit_factor: Decimal | None
    winning_trades: int
    losing_trades: int
    max_consecutive_losses: int
    target_hits: int
    stop_hits: int
    session_exits: int
    unresolved_positions: int = 0
    trades: list[SpotTrade]


def _sweep(
    bars: list[NormalizedCandle],
    previous: list[NormalizedCandle],
    cutoff: datetime,
    atr_period: int,
) -> Signal | None:
    high, low = max(bar.high for bar in previous), min(bar.low for bar in previous)
    for index in range(atr_period, len(bars) - 1):
        bar = bars[index]
        if utc(bar.timestamp) > cutoff:
            break
        if bar.high > high > bar.close:
            signal = make_signal(bars[index + 1], -1, bar.high, atr_at(bars, index, atr_period))
        elif bar.low < low < bar.close:
            signal = make_signal(bars[index + 1], 1, bar.low, atr_at(bars, index, atr_period))
        else:
            continue
        if signal:
            return signal
    return None


def _trade(day: date, bars: list[NormalizedCandle], signal: Signal, costs: Decimal) -> SpotTrade:
    sequence = [bar for bar in bars if utc(bar.timestamp) >= signal.at]
    entry = sequence[0].open
    up = signal.side == "CE"
    exit_price, reason = sequence[-1].close, "Session close"
    for bar in sequence:
        if bar.open <= signal.stop if up else bar.open >= signal.stop:
            exit_price, reason = bar.open, "Gap stop"
            break
        if bar.low <= signal.stop if up else bar.high >= signal.stop:
            exit_price, reason = signal.stop, "Stop"
            break
        if bar.high >= signal.target if up else bar.low <= signal.target:
            exit_price, reason = signal.target, "Target"
            break
    movement = exit_price - entry if up else entry - exit_price
    return SpotTrade(
        session=day,
        entry_at=signal.at,
        direction="UP" if up else "DOWN",
        entry=entry,
        stop=signal.stop,
        target=signal.target,
        exit=exit_price,
        exit_reason=reason,
        after_cost_r=(movement - costs) / abs(entry - signal.stop),
    )


def _orb_intraday(
    bars: list[NormalizedCandle], timeframe: Timeframe, cutoff: datetime
) -> Signal | None:
    opening_count = {Timeframe.M5: 6, Timeframe.M15: 2, Timeframe.M30: 1}[timeframe]
    opening = bars[:opening_count]
    high, low = max(bar.high for bar in opening), min(bar.low for bar in opening)
    if timeframe is Timeframe.M5:
        return orb_signal(bars, high, low, cutoff)
    for index in range(5, len(bars) - 1):
        bar, previous, next_bar = bars[index], bars[index - 1], bars[index + 1]
        if utc(bar.timestamp) > cutoff:
            break
        if bar.close > high >= previous.close:
            direction = 1
        elif bar.close < low <= previous.close:
            direction = -1
        else:
            continue
        atr = atr_at(bars, index, 5)
        signal = make_signal(next_bar, direction, bar.close - direction * atr, atr)
        if signal:
            return signal
    return None


def _intraday_groups(
    candles: list[NormalizedCandle], timeframe: Timeframe, end: date
) -> dict[date, list[NormalizedCandle]]:
    grouped: dict[date, list[NormalizedCandle]] = defaultdict(list)
    for bar in candles:
        day = utc(bar.timestamp).astimezone(IST).date()
        if (
            day <= end
            and bar.instrument == "NIFTY"
            and bar.source == "upstox"
            and bar.data_mode is DataMode.LIVE
            and bar.quality is DataQuality.VALID
            and bar.timeframe is timeframe
            and session_time(day, 9, 15) <= utc(bar.timestamp) < session_time(day, 15, 30)
        ):
            grouped[day].append(bar)
    return grouped


def _complete_intraday(bars: list[NormalizedCandle], day: date, timeframe: Timeframe) -> bool:
    expected = {Timeframe.M5: 75, Timeframe.M15: 25, Timeframe.M30: 13}[timeframe]
    width = timedelta(minutes={Timeframe.M5: 5, Timeframe.M15: 15, Timeframe.M30: 30}[timeframe])
    first = session_time(day, 9, 15)
    return len(bars) == expected and all(
        utc(bar.timestamp) == first + index * width for index, bar in enumerate(bars)
    )


def run_spot_backtest(
    strategy: SpotStrategy,
    start: date,
    end: date,
    cost_points: Decimal,
    candles: list[NormalizedCandle],
    timeframe: Timeframe = Timeframe.M5,
    daily_candles: list[NormalizedCandle] | None = None,
    known_closed_days: frozenset[date] = frozenset(),
) -> SpotBacktest:
    if timeframe is Timeframe.D1:
        if strategy == "nifty-swing-breakout":
            return _run_swing_backtest(start, end, cost_points, candles)
        return _run_daily_level_backtest(strategy, start, end, cost_points, candles)
    if timeframe not in {Timeframe.M5, Timeframe.M15, Timeframe.M30}:
        raise ValueError("Unsupported research timeframe")
    if strategy == "nifty-swing-breakout":
        if daily_candles is None:
            raise ValueError("Intraday swing execution requires daily signal candles")
        return _run_swing_intraday(start, end, cost_points, candles, daily_candles, timeframe)
    grouped = _intraday_groups(candles, timeframe, end)
    complete = incomplete = 0
    trades: list[SpotTrade] = []
    previous: list[NormalizedCandle] = []
    previous_day: date | None = None
    for day, rows in sorted(grouped.items()):
        bars = sorted(rows, key=lambda bar: utc(bar.timestamp))
        if not _complete_intraday(bars, day, timeframe):
            incomplete += int(day >= start)
            previous = []
            previous_day = None
            continue
        if previous_day is not None:
            gap = (day - previous_day).days
            if any(
                (missing_day := previous_day + timedelta(days=offset)).weekday() < 5
                and missing_day not in known_closed_days
                for offset in range(1, gap)
            ):
                previous = []
        if day >= start:
            complete += 1
            cutoff = session_time(day, 14, 0)
            signal_bars = bars[:-1] if timeframe is Timeframe.M30 else bars
            signal = (
                _orb_intraday(signal_bars, timeframe, cutoff)
                if strategy == "nifty-orb"
                else _sweep(signal_bars, previous, cutoff, 14 if timeframe is Timeframe.M5 else 5)
                if previous
                else None
            )
            if signal:
                trades.append(_trade(day, bars, signal, cost_points))
        previous = bars
        previous_day = day
    missing = sum(
        (start + timedelta(days=i)).weekday() < 5 and start + timedelta(days=i) not in grouped
        for i in range((end - start).days + 1)
    )
    return _summarize(
        strategy, timeframe, start, end, cost_points, complete, incomplete, missing, trades
    )


def _summarize(
    strategy: SpotStrategy,
    timeframe: Timeframe,
    start: date,
    end: date,
    cost_points: Decimal,
    complete: int,
    incomplete: int,
    missing: int,
    trades: list[SpotTrade],
    unresolved_positions: int = 0,
) -> SpotBacktest:
    total = peak = drawdown = ZERO
    losing_streak = max_losing_streak = 0
    for trade in trades:
        total += trade.after_cost_r
        trade.equity_r = total
        peak = max(total, peak)
        drawdown = max(drawdown, peak - total)
        losing_streak = losing_streak + 1 if trade.after_cost_r < 0 else 0
        max_losing_streak = max(max_losing_streak, losing_streak)
    wins = [trade.after_cost_r for trade in trades if trade.after_cost_r > 0]
    losses = [trade.after_cost_r for trade in trades if trade.after_cost_r < 0]
    loss_total = -sum(losses, ZERO)
    return SpotBacktest(
        strategy=strategy,
        timeframe=timeframe,
        variant=_variant(strategy, timeframe),
        start=start,
        end=end,
        source=(
            f"Upstox NIFTY spot · 1D signal + {timeframe.value} execution"
            if strategy == "nifty-swing-breakout" and timeframe is not Timeframe.D1
            else f"Upstox NIFTY spot · {timeframe.value} candles"
        ),
        cost_points=cost_points,
        complete_sessions=complete,
        incomplete_sessions=incomplete,
        weekdays_without_candles=missing,
        trades=trades,
        total_r=total,
        average_r=total / len(trades) if trades else None,
        win_rate=Decimal(sum(trade.after_cost_r > 0 for trade in trades)) / len(trades)
        if trades
        else None,
        max_drawdown_r=drawdown if trades else None,
        median_r=Decimal(median([trade.after_cost_r for trade in trades])) if trades else None,
        profit_factor=sum(wins, ZERO) / loss_total if loss_total > 0 else None,
        winning_trades=len(wins),
        losing_trades=len(losses),
        max_consecutive_losses=max_losing_streak,
        target_hits=sum(trade.exit_reason == "Target" for trade in trades),
        stop_hits=sum(trade.exit_reason in {"Stop", "Gap stop"} for trade in trades),
        session_exits=sum(trade.exit_reason in {"Session close", "Time exit"} for trade in trades),
        unresolved_positions=unresolved_positions,
    )


def _variant(strategy: SpotStrategy, timeframe: Timeframe) -> str:
    if strategy == "nifty-orb":
        return (
            "Daily prior-session range breakout · separate from ORB"
            if timeframe is Timeframe.D1
            else f"First 30-minute opening range · {timeframe.value} confirmation"
        )
    if strategy == "nifty-sweep":
        return f"Previous-session sweep / reclaim · {timeframe.value} confirmation"
    return (
        "Daily trend breakout · daily execution"
        if timeframe is Timeframe.D1
        else f"Daily trend breakout · {timeframe.value} execution"
    )


def _daily_rows(
    candles: list[NormalizedCandle], end: date
) -> tuple[list[NormalizedCandle], dict[date, NormalizedCandle]]:
    daily: dict[date, NormalizedCandle] = {}
    for bar in candles:
        day = utc(bar.timestamp).astimezone(IST).date()
        if (
            day <= end
            and bar.instrument == "NIFTY"
            and bar.source == "upstox"
            and bar.data_mode is DataMode.LIVE
            and bar.quality is DataQuality.VALID
            and bar.timeframe is Timeframe.D1
        ):
            if day in daily:
                raise ValueError("Duplicate daily candle in swing research")
            daily[day] = bar
    return [bar for _, bar in sorted(daily.items())], daily


def _swing_signal(rows: list[NormalizedCandle], index: int) -> bool:
    if index < 50:
        return False
    prior = rows[index - 20 : index]
    closes = [bar.close for bar in rows[index - 49 : index + 1]]
    return (
        rows[index].close > max(bar.high for bar in prior)
        and sum(closes[-20:], ZERO) / 20 > sum(closes, ZERO) / 50
    )


def _daily_level_signal(
    strategy: SpotStrategy, rows: list[NormalizedCandle], index: int
) -> Signal | None:
    if index < 14 or index + 1 >= len(rows):
        return None
    bar, previous, next_bar = rows[index], rows[index - 1], rows[index + 1]
    if strategy == "nifty-orb":
        if bar.close > previous.high:
            direction, stop = 1, bar.close - atr_at(rows, index)
        elif bar.close < previous.low:
            direction, stop = -1, bar.close + atr_at(rows, index)
        else:
            return None
    elif bar.high > previous.high > bar.close:
        direction, stop = -1, bar.high
    elif bar.low < previous.low < bar.close:
        direction, stop = 1, bar.low
    else:
        return None
    return make_signal(next_bar, direction, stop, atr_at(rows, index))


def _daily_trade(
    rows: list[NormalizedCandle], entry_index: int, signal: Signal, costs: Decimal
) -> tuple[SpotTrade, int] | None:
    entry = rows[entry_index].open
    up = signal.side == "CE"
    last_index = min(entry_index + 9, len(rows) - 1)
    outcome: tuple[int, Decimal, str] | None = None
    for held in range(entry_index, last_index + 1):
        bar = rows[held]
        if bar.open <= signal.stop if up else bar.open >= signal.stop:
            outcome = held, bar.open, "Gap stop"
            break
        if bar.open >= signal.target if up else bar.open <= signal.target:
            outcome = held, signal.target, "Target"
            break
        if bar.low <= signal.stop if up else bar.high >= signal.stop:
            outcome = held, signal.stop, "Stop"
            break
        if bar.high >= signal.target if up else bar.low <= signal.target:
            outcome = held, signal.target, "Target"
            break
    if outcome is None and last_index == entry_index + 9:
        outcome = last_index, rows[last_index].close, "Time exit"
    if outcome is None:
        return None
    exit_index, exit_price, reason = outcome
    movement = exit_price - entry if up else entry - exit_price
    entry_day = utc(rows[entry_index].timestamp).astimezone(IST).date()
    return SpotTrade(
        session=entry_day,
        entry_at=rows[entry_index].timestamp,
        direction="UP" if up else "DOWN",
        entry=entry,
        stop=signal.stop,
        target=signal.target,
        exit=exit_price,
        exit_reason=reason,
        after_cost_r=(movement - costs) / abs(entry - signal.stop),
    ), exit_index


def _missing_days(start: date, end: date, observed: Mapping[date, object]) -> int:
    return sum(
        (start + timedelta(days=i)).weekday() < 5 and start + timedelta(days=i) not in observed
        for i in range((end - start).days + 1)
    )


def _run_daily_level_backtest(
    strategy: SpotStrategy,
    start: date,
    end: date,
    costs: Decimal,
    candles: list[NormalizedCandle],
) -> SpotBacktest:
    rows, daily = _daily_rows(candles, end)
    trades: list[SpotTrade] = []
    unresolved = 0
    index = 14
    while index < len(rows) - 1:
        signal_day = utc(rows[index].timestamp).astimezone(IST).date()
        if signal_day < start:
            index += 1
            continue
        signal = _daily_level_signal(strategy, rows, index)
        entry_index = index + 1
        if signal is None:
            index += 1
            continue
        if utc(rows[entry_index].timestamp).astimezone(IST).date() > end:
            break
        outcome = _daily_trade(rows, entry_index, signal, costs)
        if outcome is None:
            unresolved += 1
            break
        trade, exit_index = outcome
        trades.append(trade)
        index = exit_index + 1
    return _summarize(
        strategy,
        Timeframe.D1,
        start,
        end,
        costs,
        sum(start <= day <= end for day in daily),
        0,
        _missing_days(start, end, daily),
        trades,
        unresolved,
    )


def _run_swing_backtest(
    start: date, end: date, costs: Decimal, candles: list[NormalizedCandle]
) -> SpotBacktest:
    rows, daily = _daily_rows(candles, end)
    trades: list[SpotTrade] = []
    unresolved = 0
    index = 50
    while index < len(rows) - 1:
        signal_day = utc(rows[index].timestamp).astimezone(IST).date()
        if signal_day < start or not _swing_signal(rows, index):
            index += 1
            continue
        entry_index = index + 1
        entry_day = utc(rows[entry_index].timestamp).astimezone(IST).date()
        if entry_day > end:
            break
        entry = rows[entry_index].open
        risk = Decimal(2) * atr_at(rows, index)
        if risk <= 0:
            index += 1
            continue
        signal = Signal(
            "CE",
            utc(rows[entry_index].timestamp),
            entry - risk,
            entry + Decimal("1.5") * risk,
        )
        outcome = _daily_trade(rows, entry_index, signal, costs)
        if outcome is None:
            unresolved += 1
            break
        trade, exit_index = outcome
        trades.append(trade)
        index = exit_index + 1
    return _summarize(
        "nifty-swing-breakout",
        Timeframe.D1,
        start,
        end,
        costs,
        sum(start <= day <= end for day in daily),
        0,
        _missing_days(start, end, daily),
        trades,
        unresolved,
    )


def _run_swing_intraday(
    start: date,
    end: date,
    costs: Decimal,
    candles: list[NormalizedCandle],
    daily_candles: list[NormalizedCandle],
    timeframe: Timeframe,
) -> SpotBacktest:
    rows, _ = _daily_rows(daily_candles, end)
    grouped = _intraday_groups(candles, timeframe, end)
    complete: dict[date, list[NormalizedCandle]] = {}
    for day, bars in grouped.items():
        ordered = sorted(bars, key=lambda bar: utc(bar.timestamp))
        if _complete_intraday(ordered, day, timeframe):
            complete[day] = ordered
    trades: list[SpotTrade] = []
    unresolved = 0
    index = 50
    while index < len(rows) - 1:
        signal_day = utc(rows[index].timestamp).astimezone(IST).date()
        if signal_day < start or not _swing_signal(rows, index):
            index += 1
            continue
        entry_index = index + 1
        entry_day = utc(rows[entry_index].timestamp).astimezone(IST).date()
        if entry_day > end:
            break
        if entry_day not in complete:
            index += 1
            continue
        entry_bar = complete[entry_day][0]
        entry = entry_bar.open
        risk = Decimal(2) * atr_at(rows, index)
        if risk <= 0:
            index += 1
            continue
        stop, target = entry - risk, entry + Decimal("1.5") * risk
        last_index = min(entry_index + 9, len(rows) - 1)
        outcome: tuple[int, Decimal, str] | None = None
        data_gap = False
        for held in range(entry_index, last_index + 1):
            day = utc(rows[held].timestamp).astimezone(IST).date()
            if day not in complete:
                data_gap = True
                break
            for bar in complete[day]:
                if bar.open <= stop:
                    outcome = held, bar.open, "Gap stop"
                    break
                if bar.open >= target:
                    outcome = held, target, "Target"
                    break
                if bar.low <= stop:
                    outcome = held, stop, "Stop"
                    break
                if bar.high >= target:
                    outcome = held, target, "Target"
                    break
            if outcome:
                break
        if outcome is None and not data_gap and last_index == entry_index + 9:
            outcome = last_index, complete[day][-1].close, "Time exit"
        if outcome is None:
            unresolved += 1
            break
        exit_index, exit_price, reason = outcome
        trades.append(
            SpotTrade(
                session=entry_day,
                entry_at=entry_bar.timestamp,
                direction="UP",
                entry=entry,
                stop=stop,
                target=target,
                exit=exit_price,
                exit_reason=reason,
                after_cost_r=(exit_price - entry - costs) / risk,
            )
        )
        index = exit_index + 1
    return _summarize(
        "nifty-swing-breakout",
        timeframe,
        start,
        end,
        costs,
        sum(start <= day <= end for day in complete),
        sum(start <= day <= end for day in grouped if day not in complete),
        _missing_days(start, end, grouped),
        trades,
        unresolved,
    )
