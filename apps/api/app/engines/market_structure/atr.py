from __future__ import annotations

from decimal import Decimal

from app.schemas.market_data import NormalizedCandle


def true_range(candle: NormalizedCandle, previous_close: Decimal | None) -> Decimal:
    values = [candle.high - candle.low]
    if previous_close is not None:
        values.extend((abs(candle.high - previous_close), abs(candle.low - previous_close)))
    return max(values)


def update_atr(
    true_ranges: list[Decimal],
    previous_atr: Decimal | None,
    new_range: Decimal,
    period: int,
) -> Decimal:
    if period < 1:
        raise ValueError("ATR period must be positive")
    if len(true_ranges) < period or previous_atr is None:
        sample = [*true_ranges[-(period - 1) :], new_range] if period > 1 else [new_range]
        return sum(sample, Decimal(0)) / Decimal(len(sample))
    return ((previous_atr * Decimal(period - 1)) + new_range) / Decimal(period)


def atr_series(candles: list[NormalizedCandle], period: int) -> list[Decimal]:
    ranges: list[Decimal] = []
    values: list[Decimal] = []
    previous_close: Decimal | None = None
    for candle in candles:
        current_range = true_range(candle, previous_close)
        value = update_atr(ranges, values[-1] if values else None, current_range, period)
        ranges.append(current_range)
        values.append(value)
        previous_close = candle.close
    return values
