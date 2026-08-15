from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.schemas import (
    LiquidityEvent,
    LiquidityEventType,
    LiquidityLevel,
    LiquiditySource,
    LiquidityStatus,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle

HIGH_SIDE = {
    LiquiditySource.PREVIOUS_DAY_HIGH,
    LiquiditySource.PREVIOUS_WEEK_HIGH,
    LiquiditySource.EQUAL_HIGHS,
    LiquiditySource.EXTERNAL_SWING_HIGH,
    LiquiditySource.SESSION_HIGH,
}
LOW_SIDE = {
    LiquiditySource.PREVIOUS_DAY_LOW,
    LiquiditySource.PREVIOUS_WEEK_LOW,
    LiquiditySource.EQUAL_LOWS,
    LiquiditySource.EXTERNAL_SWING_LOW,
    LiquiditySource.SESSION_LOW,
}


def _event(
    candle: NormalizedCandle,
    level: LiquidityLevel,
    event_type: LiquidityEventType,
    status: LiquidityStatus,
    extreme: Decimal,
    reclaimed: bool,
    strength: int,
) -> LiquidityEvent:
    return LiquidityEvent(
        id=deterministic_id(
            MARKET_STRUCTURE_ENGINE_VERSION,
            event_type,
            level.id,
            candle.timestamp.isoformat(),
        ),
        instrument=candle.instrument,
        timeframe=candle.timeframe,
        event_type=event_type,
        level_id=level.id,
        level_type=level.source_type,
        level=level.reference_price,
        extreme=extreme,
        status=status,
        reclaimed=reclaimed,
        strength=strength,
        occurred_at=candle.timestamp,
        confirmed_at=candle.timestamp,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        metadata={},
    )


def evaluate_liquidity(
    candle: NormalizedCandle,
    candle_index: int,
    levels: list[LiquidityLevel],
    atr: Decimal,
    config: EngineConfig,
) -> tuple[list[LiquidityLevel], list[LiquidityEvent]]:
    excursion = atr * config.sweep_excursion_atr
    updated: list[LiquidityLevel] = []
    events: list[LiquidityEvent] = []
    for level in levels:
        current = level
        if level.confirmed_at >= candle.timestamp or level.source_type not in HIGH_SIDE | LOW_SIDE:
            updated.append(current)
            continue
        swept_index = int(level.metadata.get("swept_index", -1))
        if level.status is LiquidityStatus.RECLAIM_PENDING:
            high_side = level.source_type in HIGH_SIDE
            reclaimed = (
                candle.close <= level.upper_bound
                if high_side
                else candle.close >= level.lower_bound
            )
            if reclaimed:
                current = level.model_copy(
                    update={"status": LiquidityStatus.RECLAIMED, "last_seen_at": candle.timestamp}
                )
                events.append(
                    _event(
                        candle,
                        level,
                        LiquidityEventType.LIQUIDITY_RECLAIM,
                        LiquidityStatus.RECLAIMED,
                        candle.high if high_side else candle.low,
                        True,
                        min(100, level.strength + 8),
                    )
                )
            elif swept_index >= 0 and candle_index - swept_index > config.reclaim_window_bars:
                current = level.model_copy(
                    update={
                        "status": LiquidityStatus.FAILED_RECLAIM,
                        "last_seen_at": candle.timestamp,
                    }
                )
                events.append(
                    _event(
                        candle,
                        level,
                        LiquidityEventType.FAILED_RECLAIM,
                        LiquidityStatus.FAILED_RECLAIM,
                        candle.high if high_side else candle.low,
                        False,
                        max(0, level.strength - 15),
                    )
                )
            updated.append(current)
            continue
        if level.status is not LiquidityStatus.ACTIVE:
            updated.append(current)
            continue

        high_side = level.source_type in HIGH_SIDE
        swept = (
            candle.high >= level.upper_bound + excursion
            if high_side
            else candle.low <= level.lower_bound - excursion
        )
        if not swept:
            updated.append(current)
            continue
        reclaimed = (
            candle.close <= level.upper_bound if high_side else candle.close >= level.lower_bound
        )
        status = LiquidityStatus.RECLAIMED if reclaimed else LiquidityStatus.RECLAIM_PENDING
        metadata = {**level.metadata, "swept_index": candle_index}
        current = level.model_copy(
            update={"status": status, "last_seen_at": candle.timestamp, "metadata": metadata}
        )
        event_type = (
            LiquidityEventType.BUY_SIDE_SWEEP if high_side else LiquidityEventType.SELL_SIDE_SWEEP
        )
        normalized_excursion = (
            (candle.high - level.upper_bound) / atr
            if high_side
            else (level.lower_bound - candle.low) / atr
        )
        strength = min(
            100, level.strength // 2 + int(normalized_excursion * 25) + (20 if reclaimed else 5)
        )
        events.append(
            _event(
                candle,
                level,
                event_type,
                status,
                candle.high if high_side else candle.low,
                reclaimed,
                strength,
            )
        )
        updated.append(current)
    return updated, events
