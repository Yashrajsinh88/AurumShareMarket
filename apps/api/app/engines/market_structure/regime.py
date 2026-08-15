from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.schemas import (
    ExternalStructure,
    RegimeState,
    RegimeType,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle


def calculate_regime(
    candles: list[NormalizedCandle],
    atr_values: list[Decimal],
    external: ExternalStructure,
    lookback: int,
) -> RegimeState:
    candle = candles[-1]
    if len(candles) < max(10, lookback // 2) or not atr_values:
        regime = RegimeType.TRANSITION
        percentile = efficiency = range_atr = None
    else:
        sample_candles = candles[-lookback:]
        sample_atr = atr_values[-lookback:]
        current_atr = sample_atr[-1]
        less = sum(value < current_atr for value in sample_atr)
        equal = sum(value == current_atr for value in sample_atr)
        percentile = (Decimal(less) + Decimal(equal) / Decimal(2)) / Decimal(len(sample_atr))
        changes = [
            abs(sample_candles[index].close - sample_candles[index - 1].close)
            for index in range(1, len(sample_candles))
        ]
        travelled = sum(changes, Decimal(0))
        efficiency = (
            abs(sample_candles[-1].close - sample_candles[0].close) / travelled
            if travelled > 0
            else Decimal(0)
        )
        total_range = max(item.high for item in sample_candles) - min(
            item.low for item in sample_candles
        )
        range_atr = total_range / current_atr if current_atr > 0 else Decimal(0)
        recent = sum(sample_atr[-5:], Decimal(0)) / Decimal(min(5, len(sample_atr)))
        older_values = sample_atr[:-5] or sample_atr
        older = sum(older_values, Decimal(0)) / Decimal(len(older_values))
        if recent >= older * Decimal("1.45"):
            regime = RegimeType.EXPANSION
        elif recent <= older * Decimal("0.70"):
            regime = RegimeType.COMPRESSION
        elif percentile >= Decimal("0.85"):
            regime = RegimeType.HIGH_VOLATILITY
        elif percentile <= Decimal("0.15"):
            regime = RegimeType.LOW_VOLATILITY
        elif external is ExternalStructure.BULLISH and efficiency >= Decimal("0.28"):
            regime = RegimeType.TRENDING_UP
        elif external is ExternalStructure.BEARISH and efficiency >= Decimal("0.28"):
            regime = RegimeType.TRENDING_DOWN
        elif efficiency <= Decimal("0.18") and range_atr <= Decimal("9"):
            regime = RegimeType.RANGING
        else:
            regime = RegimeType.TRANSITION
    return RegimeState(
        id=deterministic_id(
            MARKET_STRUCTURE_ENGINE_VERSION,
            candle.instrument,
            candle.timeframe,
            "regime",
            candle.timestamp.isoformat(),
        ),
        instrument=candle.instrument,
        timeframe=candle.timeframe,
        regime=regime,
        atr_percentile=percentile,
        directional_efficiency=efficiency,
        range_atr=range_atr,
        as_of=candle.timestamp,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
    )
