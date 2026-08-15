from __future__ import annotations

from decimal import Decimal

from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.liquidity import HIGH_SIDE, LOW_SIDE
from app.engines.market_structure.schemas import (
    AcceptanceState,
    BreakoutEvent,
    BreakoutState,
    ExternalStructure,
    LiquidityLevel,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.schemas.market_data import NormalizedCandle


def _relative_volume(candles: list[NormalizedCandle]) -> Decimal | None:
    current = candles[-1].volume
    prior = [candle.volume for candle in candles[-21:-1] if candle.volume is not None]
    if current is None or len(prior) < 5:
        return None
    average = sum(prior, Decimal(0)) / Decimal(len(prior))
    return current / average if average else None


def _build_event(
    candle: NormalizedCandle,
    level: LiquidityLevel,
    state: BreakoutState,
    penetration_atr: Decimal,
    acceptance: AcceptanceState,
    quality: int,
    available: list[str],
    missing: list[str],
    metadata: dict[str, object],
) -> BreakoutEvent:
    return BreakoutEvent(
        id=deterministic_id(
            MARKET_STRUCTURE_ENGINE_VERSION,
            state,
            level.id,
            candle.timestamp.isoformat(),
        ),
        instrument=candle.instrument,
        timeframe=candle.timeframe,
        state=state,
        level_id=level.id,
        level=level.reference_price,
        close=candle.close,
        penetration_atr=penetration_atr,
        acceptance=acceptance,
        quality=max(0, min(100, quality)),
        available_components=available,
        missing_components=missing,
        occurred_at=candle.timestamp,
        confirmed_at=candle.timestamp,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        metadata=metadata,
    )


def _evaluate_retest(
    candle: NormalizedCandle,
    level: LiquidityLevel,
    previous: BreakoutEvent,
    candle_index: int,
    high_side: bool,
) -> BreakoutEvent | None:
    touched = candle.low <= level.upper_bound if high_side else candle.high >= level.lower_bound
    if not touched:
        return None
    held = (
        candle.close >= level.reference_price
        if high_side
        else candle.close <= level.reference_price
    )
    state = BreakoutState.RETEST_HOLD if held else BreakoutState.RETEST_FAIL
    acceptance = (
        AcceptanceState.ACCEPTED_ABOVE
        if high_side and held
        else AcceptanceState.ACCEPTED_BELOW
        if held
        else AcceptanceState.REJECTED_ABOVE
        if high_side
        else AcceptanceState.REJECTED_BELOW
    )
    return _build_event(
        candle,
        level,
        state,
        Decimal(0),
        acceptance,
        72 if held else 38,
        ["retest behavior"],
        [],
        {
            "candle_index": candle_index,
            "origin_candle_index": previous.metadata.get(
                "origin_candle_index", previous.metadata.get("candle_index", candle_index)
            ),
            "origin_event_id": previous.metadata.get("origin_event_id", previous.id),
        },
    )


def evaluate_breakouts(
    candles: list[NormalizedCandle],
    candle_index: int,
    levels: list[LiquidityLevel],
    existing: list[BreakoutEvent],
    atr: Decimal,
    external: ExternalStructure,
    config: EngineConfig,
) -> list[BreakoutEvent]:
    if not candles or atr <= 0:
        return []
    candle = candles[-1]
    new_events: list[BreakoutEvent] = []
    relative_volume = _relative_volume(candles) if config.volume_rules_enabled else None
    latest_by_level = {event.level_id: event for event in existing}
    for level in levels:
        if level.confirmed_at >= candle.timestamp or level.source_type not in HIGH_SIDE | LOW_SIDE:
            continue
        high_side = level.source_type in HIGH_SIDE
        previous = latest_by_level.get(level.id)
        if previous is not None:
            age = candle_index - int(previous.metadata.get("candle_index", candle_index))
            if age <= 0:
                continue
            beyond = (
                candle.close > level.upper_bound if high_side else candle.close < level.lower_bound
            )
            back_inside = (
                candle.close < level.lower_bound if high_side else candle.close > level.upper_bound
            )
            if previous.state is BreakoutState.RETEST_PENDING:
                origin_index = int(
                    previous.metadata.get(
                        "origin_candle_index", previous.metadata.get("candle_index", candle_index)
                    )
                )
                if candle_index - origin_index <= config.retest_window_bars:
                    retest = _evaluate_retest(candle, level, previous, candle_index, high_side)
                    if retest is not None:
                        new_events.append(retest)
                continue
            if previous.state in {BreakoutState.BREAKOUT_PENDING, BreakoutState.BREAKDOWN_PENDING}:
                if back_inside and age <= config.failure_window_bars:
                    state = (
                        BreakoutState.FAILED_BREAKOUT
                        if high_side
                        else BreakoutState.FAILED_BREAKDOWN
                    )
                    acceptance = (
                        AcceptanceState.REJECTED_ABOVE
                        if high_side
                        else AcceptanceState.REJECTED_BELOW
                    )
                    new_events.append(
                        _build_event(
                            candle,
                            level,
                            state,
                            Decimal(0),
                            acceptance,
                            42,
                            ["close acceptance"],
                            ["follow-through"],
                            {"candle_index": candle_index, "origin_event_id": previous.id},
                        )
                    )
                elif beyond:
                    state = (
                        BreakoutState.BREAKOUT_CONFIRMED
                        if high_side
                        else BreakoutState.BREAKDOWN_CONFIRMED
                    )
                    acceptance = (
                        AcceptanceState.ACCEPTED_ABOVE
                        if high_side
                        else AcceptanceState.ACCEPTED_BELOW
                    )
                    new_events.append(
                        _build_event(
                            candle,
                            level,
                            state,
                            previous.penetration_atr,
                            acceptance,
                            min(100, previous.quality + 15),
                            [*previous.available_components, "follow-through"],
                            previous.missing_components,
                            {"candle_index": candle_index, "origin_event_id": previous.id},
                        )
                    )
                continue
            if (
                previous.state
                in {BreakoutState.BREAKOUT_CONFIRMED, BreakoutState.BREAKDOWN_CONFIRMED}
                and age <= config.retest_window_bars
            ):
                retest = _evaluate_retest(candle, level, previous, candle_index, high_side)
                if retest is not None:
                    new_events.append(retest)
                else:
                    new_events.append(
                        _build_event(
                            candle,
                            level,
                            BreakoutState.RETEST_PENDING,
                            Decimal(0),
                            previous.acceptance,
                            previous.quality,
                            ["retest window"],
                            ["retest behavior"],
                            {
                                "candle_index": candle_index,
                                "origin_candle_index": previous.metadata.get(
                                    "candle_index", candle_index
                                ),
                                "origin_event_id": previous.id,
                            },
                        )
                    )
                continue
            continue

        penetration = (
            candle.close - level.upper_bound if high_side else level.lower_bound - candle.close
        )
        if penetration <= 0:
            continue
        penetration_atr = penetration / atr
        body_span = candle.high - candle.low
        close_location = (
            (candle.close - candle.low) / body_span
            if high_side and body_span > 0
            else (candle.high - candle.close) / body_span
            if body_span > 0
            else Decimal(0)
        )
        confirmed = (
            penetration_atr >= config.breakout_penetration_atr and close_location >= Decimal("0.60")
        )
        state = (
            BreakoutState.BREAKOUT_CONFIRMED
            if high_side and confirmed
            else BreakoutState.BREAKOUT_PENDING
            if high_side
            else BreakoutState.BREAKDOWN_CONFIRMED
            if confirmed
            else BreakoutState.BREAKDOWN_PENDING
        )
        acceptance = (
            AcceptanceState.ACCEPTED_ABOVE
            if high_side and confirmed
            else AcceptanceState.ACCEPTED_BELOW
            if confirmed
            else AcceptanceState.PENDING
        )
        available = ["close acceptance", "ATR penetration", "structure alignment"]
        missing = ["follow-through", "retest behavior", "flow confirmation"]
        quality = (20 if close_location >= Decimal("0.60") else 8) + min(
            15, int(penetration_atr * 40)
        )
        aligned = (high_side and external is ExternalStructure.BULLISH) or (
            not high_side and external is ExternalStructure.BEARISH
        )
        quality += 10 if aligned else 3
        if relative_volume is None:
            missing.append("relative volume")
        else:
            available.append("relative volume")
            quality += min(15, int(relative_volume * 8))
        new_events.append(
            _build_event(
                candle,
                level,
                state,
                penetration_atr,
                acceptance,
                quality,
                available,
                missing,
                {"candle_index": candle_index},
            )
        )
    return new_events
