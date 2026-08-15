from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.schemas import (
    AcceptanceState,
    ExternalStructure,
    InternalStructure,
    StructureClass,
    StructureEvent,
    StructureEventType,
    SwingLabel,
    SwingPoint,
    SwingType,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle


def _last_label(
    swings: list[SwingPoint], structure_class: StructureClass, swing_type: SwingType
) -> SwingLabel | None:
    matches = [
        swing.label
        for swing in swings
        if swing.structure_class is structure_class and swing.swing_type is swing_type
    ]
    return matches[-1] if matches else None


def derive_structure(
    swings: list[SwingPoint],
) -> tuple[ExternalStructure, InternalStructure]:
    external_high = _last_label(swings, StructureClass.EXTERNAL, SwingType.HIGH)
    external_low = _last_label(swings, StructureClass.EXTERNAL, SwingType.LOW)
    if external_high is None or external_low is None:
        external = ExternalStructure.INSUFFICIENT
    elif external_high is SwingLabel.HH and external_low is SwingLabel.HL:
        external = ExternalStructure.BULLISH
    elif external_high is SwingLabel.LH and external_low is SwingLabel.LL:
        external = ExternalStructure.BEARISH
    elif external_high is SwingLabel.EQH or external_low is SwingLabel.EQL:
        external = ExternalStructure.RANGE
    elif external_high in {SwingLabel.HH, SwingLabel.LH} or external_low in {
        SwingLabel.HL,
        SwingLabel.LL,
    }:
        external = ExternalStructure.TRANSITION
    else:
        external = ExternalStructure.NEUTRAL

    internal_high = _last_label(swings, StructureClass.INTERNAL, SwingType.HIGH)
    internal_low = _last_label(swings, StructureClass.INTERNAL, SwingType.LOW)
    if internal_high is None or internal_low is None:
        internal = InternalStructure.INSUFFICIENT
    elif internal_high is SwingLabel.HH and internal_low is SwingLabel.HL:
        internal = (
            InternalStructure.RECOVERY
            if external is ExternalStructure.BEARISH
            else InternalStructure.BULLISH
        )
    elif internal_high is SwingLabel.LH and internal_low is SwingLabel.LL:
        internal = (
            InternalStructure.PULLBACK
            if external is ExternalStructure.BULLISH
            else InternalStructure.BEARISH
        )
    elif internal_high is SwingLabel.EQH or internal_low is SwingLabel.EQL:
        internal = InternalStructure.RANGE
    elif internal_high in {SwingLabel.HH, SwingLabel.LH} or internal_low in {
        SwingLabel.HL,
        SwingLabel.LL,
    }:
        internal = InternalStructure.TRANSITION
    else:
        internal = InternalStructure.NEUTRAL
    return external, internal


def _relative_volume(candles: list[NormalizedCandle]) -> Decimal | None:
    current = candles[-1].volume
    history = [candle.volume for candle in candles[-21:-1] if candle.volume is not None]
    if current is None or len(history) < 5:
        return None
    average = sum(history, Decimal(0)) / Decimal(len(history))
    return current / average if average > 0 else None


def _event_type(
    direction: str,
    structure_class: StructureClass,
    external: ExternalStructure,
    internal: InternalStructure,
) -> StructureEventType:
    if structure_class is StructureClass.EXTERNAL:
        if direction == "BULLISH" and external is ExternalStructure.BEARISH:
            return StructureEventType.BULLISH_EXTERNAL_CHOCH
        if direction == "BEARISH" and external is ExternalStructure.BULLISH:
            return StructureEventType.BEARISH_EXTERNAL_CHOCH
    else:
        bearish_internal = internal in {InternalStructure.BEARISH, InternalStructure.PULLBACK}
        bullish_internal = internal in {InternalStructure.BULLISH, InternalStructure.RECOVERY}
        if direction == "BULLISH" and bearish_internal:
            return StructureEventType.BULLISH_INTERNAL_CHOCH
        if direction == "BEARISH" and bullish_internal:
            return StructureEventType.BEARISH_INTERNAL_CHOCH
    return (
        StructureEventType.BULLISH_BOS if direction == "BULLISH" else StructureEventType.BEARISH_BOS
    )


def detect_structure_events(
    candles: list[NormalizedCandle],
    atr: Decimal,
    swings: list[SwingPoint],
    broken_swing_ids: set[str],
    external: ExternalStructure,
    internal: InternalStructure,
    config: EngineConfig,
) -> list[StructureEvent]:
    if not candles or atr <= 0:
        return []
    candle = candles[-1]
    body_range = candle.high - candle.low
    relative_volume = _relative_volume(candles) if config.volume_rules_enabled else None
    candidates: list[SwingPoint] = []
    for structure_class in StructureClass:
        for swing_type in SwingType:
            matches = [
                swing
                for swing in swings
                if swing.structure_class is structure_class and swing.swing_type is swing_type
            ]
            if matches:
                candidates.append(matches[-1])

    events: list[StructureEvent] = []
    minimum_penetration = atr * config.bos_penetration_atr
    for swing in candidates:
        if swing.id in broken_swing_ids or swing.confirmed_at >= candle.timestamp:
            continue
        bullish = swing.swing_type is SwingType.HIGH
        penetration = candle.close - swing.price if bullish else swing.price - candle.close
        if penetration < minimum_penetration:
            continue
        close_location = (
            (candle.close - candle.low) / body_range
            if bullish and body_range > 0
            else (candle.high - candle.close) / body_range
            if body_range > 0
            else Decimal(0)
        )
        if close_location < Decimal("0.55"):
            continue
        direction = "BULLISH" if bullish else "BEARISH"
        event_type = _event_type(direction, swing.structure_class, external, internal)
        penetration_atr = penetration / atr
        quality = 45 + min(25, int(penetration_atr * 30))
        quality += min(15, int(close_location * 15))
        if relative_volume is not None and relative_volume >= Decimal("1.2"):
            quality += 10
        quality = min(100, quality)
        acceptance = AcceptanceState.ACCEPTED_ABOVE if bullish else AcceptanceState.ACCEPTED_BELOW
        events.append(
            StructureEvent(
                id=deterministic_id(
                    MARKET_STRUCTURE_ENGINE_VERSION,
                    candle.instrument,
                    candle.timeframe,
                    event_type,
                    swing.id,
                    candle.timestamp.isoformat(),
                ),
                instrument=candle.instrument,
                timeframe=candle.timeframe,
                event_type=event_type,
                structure_class=swing.structure_class,
                broken_swing_id=swing.id,
                broken_level=swing.price,
                break_close=candle.close,
                penetration_atr=penetration_atr,
                relative_volume=relative_volume,
                acceptance=acceptance,
                quality=quality,
                occurred_at=candle.timestamp,
                confirmed_at=candle.timestamp,
                engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
                metadata={"pivot_timestamp": swing.pivot_timestamp.isoformat()},
            )
        )
    return events
