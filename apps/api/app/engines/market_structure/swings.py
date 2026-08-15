from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.schemas import (
    StructureClass,
    SwingLabel,
    SwingPoint,
    SwingType,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle


def equality_tolerance(atr: Decimal, tick_size: Decimal, config: EngineConfig) -> Decimal:
    return max(tick_size * config.equal_level_ticks, atr * config.equal_level_atr)


def _structure_class(
    swing_type: SwingType,
    price: Decimal,
    atr: Decimal,
    existing: list[SwingPoint],
    config: EngineConfig,
) -> StructureClass:
    external = [swing for swing in existing if swing.structure_class is StructureClass.EXTERNAL]
    if not external:
        return StructureClass.EXTERNAL
    last_external = external[-1]
    if last_external.swing_type is swing_type:
        extends_extreme = (
            price > last_external.price
            if swing_type is SwingType.HIGH
            else price < last_external.price
        )
        return StructureClass.EXTERNAL if extends_extreme else StructureClass.INTERNAL
    displacement = abs(price - last_external.price)
    if displacement >= atr * config.external_swing_atr:
        return StructureClass.EXTERNAL
    return StructureClass.INTERNAL


def _label(
    swing_type: SwingType,
    price: Decimal,
    structure_class: StructureClass,
    atr: Decimal,
    tick_size: Decimal,
    existing: list[SwingPoint],
    config: EngineConfig,
) -> SwingLabel:
    comparable = [
        swing
        for swing in existing
        if swing.swing_type is swing_type and swing.structure_class is structure_class
    ]
    if not comparable:
        return SwingLabel.UNCLASSIFIED
    previous = comparable[-1]
    tolerance = equality_tolerance(atr, tick_size, config)
    delta = price - previous.price
    if abs(delta) <= tolerance:
        return SwingLabel.EQH if swing_type is SwingType.HIGH else SwingLabel.EQL
    if swing_type is SwingType.HIGH:
        return SwingLabel.HH if delta > 0 else SwingLabel.LH
    return SwingLabel.HL if delta > 0 else SwingLabel.LL


def detect_confirmed_swings(
    candles: list[NormalizedCandle],
    atr_values: list[Decimal],
    existing: list[SwingPoint],
    config: EngineConfig,
    tick_size: Decimal,
) -> list[SwingPoint]:
    right = config.pivot_right_bars
    left = config.pivot_left_bars
    pivot_index = len(candles) - right - 1
    if pivot_index < left or len(candles) != len(atr_values):
        return []
    window = candles[pivot_index - left : pivot_index + right + 1]
    pivot = candles[pivot_index]
    pivot_atr = atr_values[pivot_index]
    highs = [candle.high for candle in window]
    lows = [candle.low for candle in window]
    is_high = pivot.high == max(highs) and highs.count(pivot.high) == 1
    is_low = pivot.low == min(lows) and lows.count(pivot.low) == 1
    if is_high and is_low:
        return []

    candidates: list[tuple[SwingType, Decimal, Decimal]] = []
    if is_high:
        candidates.append((SwingType.HIGH, pivot.high, pivot.high - min(lows)))
    if is_low:
        candidates.append((SwingType.LOW, pivot.low, max(highs) - pivot.low))

    confirmed: list[SwingPoint] = []
    confirmation_candle = candles[-1]
    for swing_type, price, displacement in candidates:
        if pivot_atr <= 0 or displacement < pivot_atr * config.minimum_swing_atr:
            continue
        all_existing = [*existing, *confirmed]
        structure_class = _structure_class(swing_type, price, pivot_atr, all_existing, config)
        label = _label(
            swing_type,
            price,
            structure_class,
            pivot_atr,
            tick_size,
            all_existing,
            config,
        )
        normalized_displacement = displacement / pivot_atr
        strength = min(100, max(0, int(30 + normalized_displacement * Decimal(28))))
        confirmed.append(
            SwingPoint(
                id=deterministic_id(
                    MARKET_STRUCTURE_ENGINE_VERSION,
                    pivot.instrument,
                    pivot.timeframe,
                    swing_type,
                    pivot.timestamp.isoformat(),
                ),
                instrument=pivot.instrument,
                timeframe=pivot.timeframe,
                price=price,
                swing_type=swing_type,
                pivot_timestamp=pivot.timestamp,
                confirmed_at=confirmation_candle.timestamp,
                detected_at=confirmation_candle.received_at,
                structure_class=structure_class,
                label=label,
                strength=strength,
                atr=pivot_atr,
                engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
            )
        )
    return confirmed
