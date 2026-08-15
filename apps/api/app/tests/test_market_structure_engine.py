from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import perf_counter

import pytest

from app.engines.market_structure.atr import atr_series, true_range
from app.engines.market_structure.breakout import evaluate_breakouts
from app.engines.market_structure.config import AnalysisProfile, get_engine_config
from app.engines.market_structure.engine import MarketStructureEngine
from app.engines.market_structure.levels import CalendarLevelTracker, update_equal_level
from app.engines.market_structure.liquidity import evaluate_liquidity
from app.engines.market_structure.multi_timeframe import build_multi_timeframe_state
from app.engines.market_structure.regime import calculate_regime
from app.engines.market_structure.schemas import (
    AcceptanceState,
    BreakoutState,
    ExternalStructure,
    InternalStructure,
    LiquidityLevel,
    LiquiditySource,
    LiquidityStatus,
    MarketStructureSnapshot,
    RegimeType,
    StructureClass,
    StructureEventType,
    SwingLabel,
    SwingPoint,
    SwingType,
)
from app.engines.market_structure.structure import derive_structure, detect_structure_events
from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle

START = datetime(2025, 1, 6, 3, 45, tzinfo=UTC)


def candle(
    index: int,
    close: Decimal | int | str,
    *,
    high: Decimal | int | str | None = None,
    low: Decimal | int | str | None = None,
    timeframe: Timeframe = Timeframe.M5,
    quality: DataQuality = DataQuality.VALID,
    freshness: Freshness = Freshness.HISTORICAL,
    volume: Decimal | None = Decimal("1000"),
) -> NormalizedCandle:
    value = Decimal(close)
    high_value = Decimal(high) if high is not None else value + Decimal("0.4")
    low_value = Decimal(low) if low is not None else value - Decimal("0.4")
    timestamp = START + timedelta(seconds=index * 300)
    return NormalizedCandle(
        instrument="XAUUSD",
        timeframe=timeframe,
        timestamp=timestamp,
        open=value - Decimal("0.1"),
        high=high_value,
        low=low_value,
        close=value,
        volume=volume,
        source="synthetic_test",
        received_at=timestamp + timedelta(milliseconds=20),
        latency_ms=20,
        freshness=freshness,
        quality=quality,
        data_mode=DataMode.DEMO,
    )


def candles(prices: Sequence[int | str | Decimal]) -> list[NormalizedCandle]:
    return [candle(index, price) for index, price in enumerate(prices)]


def test_true_range_and_wilder_atr_are_deterministic() -> None:
    sequence = [
        candle(0, 10, high=12, low=9),
        candle(1, 13, high=14, low=11),
        candle(2, 12, high=15, low=10),
    ]
    assert true_range(sequence[1], sequence[0].close) == Decimal(4)
    first = atr_series(sequence, 2)
    second = atr_series(sequence, 2)
    assert first == second == [Decimal(3), Decimal("3.5"), Decimal("4.25")]


def test_pivot_is_unknown_until_right_side_confirmation() -> None:
    config = replace(get_engine_config(AnalysisProfile.GOLD), minimum_swing_atr=Decimal("0.1"))
    engine = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    sequence = candles([10, 11, 12, 16, 13, 12, 11])
    for item in sequence[:-1]:
        snapshot = engine.process_candle(item)
        assert not any(swing.pivot_timestamp == sequence[3].timestamp for swing in snapshot.swings)
    snapshot = engine.process_candle(sequence[-1])
    pivot = next(
        swing for swing in snapshot.swings if swing.pivot_timestamp == sequence[3].timestamp
    )
    assert pivot.swing_type is SwingType.HIGH
    assert pivot.confirmed_at == sequence[6].timestamp
    assert pivot.confirmed_at > pivot.pivot_timestamp
    assert pivot.price == sequence[3].high


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        ([10, 12, 11, 15, 13, 17, 14, 18, 16], {SwingLabel.HH, SwingLabel.HL}),
        ([18, 16, 17, 14, 16, 12, 15, 10, 12], {SwingLabel.LH, SwingLabel.LL}),
    ],
)
def test_hh_hl_lh_ll_classification(prices: list[int], expected: set[SwingLabel]) -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD),
        pivot_left_bars=1,
        pivot_right_bars=1,
        minimum_swing_atr=Decimal("0.1"),
        external_swing_atr=Decimal("0.3"),
    )
    engine = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    snapshot = engine.replay(candles(prices))
    assert expected <= {swing.label for swing in snapshot.swings}
    assert any(swing.structure_class is StructureClass.EXTERNAL for swing in snapshot.swings)


def test_detected_swings_preserve_price_and_internal_external_invariants() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD),
        pivot_left_bars=1,
        pivot_right_bars=1,
        minimum_swing_atr=Decimal("0.1"),
        external_swing_atr=Decimal(10),
    )
    sequence = candles([10, 15, 12, 14, 13, 16, 14])
    snapshot = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01")).replay(
        sequence
    )
    source = {item.timestamp: item for item in sequence}
    assert {item.structure_class for item in snapshot.swings} == set(StructureClass)
    for item in snapshot.swings:
        expected_price = (
            source[item.pivot_timestamp].high
            if item.swing_type is SwingType.HIGH
            else source[item.pivot_timestamp].low
        )
        assert item.price == expected_price
        assert item.confirmed_at >= item.pivot_timestamp


@pytest.mark.parametrize(
    ("external_labels", "internal_labels", "expected_external", "expected_internal"),
    [
        (
            (SwingLabel.HH, SwingLabel.HL),
            (SwingLabel.LH, SwingLabel.LL),
            ExternalStructure.BULLISH,
            InternalStructure.PULLBACK,
        ),
        (
            (SwingLabel.LH, SwingLabel.LL),
            (SwingLabel.HH, SwingLabel.HL),
            ExternalStructure.BEARISH,
            InternalStructure.RECOVERY,
        ),
        (
            (SwingLabel.EQH, SwingLabel.EQL),
            (SwingLabel.EQH, SwingLabel.EQL),
            ExternalStructure.RANGE,
            InternalStructure.RANGE,
        ),
    ],
)
def test_external_and_internal_structure_states(
    external_labels: tuple[SwingLabel, SwingLabel],
    internal_labels: tuple[SwingLabel, SwingLabel],
    expected_external: ExternalStructure,
    expected_internal: InternalStructure,
) -> None:
    points = [
        swing(
            "external-high",
            SwingType.HIGH,
            StructureClass.EXTERNAL,
            105,
            1,
            2,
            external_labels[0],
        ),
        swing(
            "external-low",
            SwingType.LOW,
            StructureClass.EXTERNAL,
            95,
            2,
            3,
            external_labels[1],
        ),
        swing(
            "internal-high",
            SwingType.HIGH,
            StructureClass.INTERNAL,
            102,
            3,
            4,
            internal_labels[0],
        ),
        swing(
            "internal-low",
            SwingType.LOW,
            StructureClass.INTERNAL,
            98,
            4,
            5,
            internal_labels[1],
        ),
    ]
    assert derive_structure(points) == (expected_external, expected_internal)


def test_profiles_use_same_engine_with_independent_sensitivity() -> None:
    sequence = candles([10, 11, 15, 11, 10, 12])
    gold = MarketStructureEngine(
        "XAUUSD", Timeframe.M5, get_engine_config(AnalysisProfile.GOLD), Decimal("0.01")
    )
    equity = MarketStructureEngine(
        "RELIANCE",
        Timeframe.M5,
        get_engine_config(AnalysisProfile.INDIA_EQUITY),
        Decimal("0.05"),
    )
    index = MarketStructureEngine(
        "NIFTY",
        Timeframe.M5,
        get_engine_config(AnalysisProfile.INDIA_INDEX),
        Decimal("0.05"),
    )
    gold_snapshot = gold.replay(sequence)
    equity_snapshot = equity.replay(
        [item.model_copy(update={"instrument": "RELIANCE"}) for item in sequence]
    )
    assert len(gold_snapshot.swings) != len(equity_snapshot.swings)
    assert gold.state.config.profile is AnalysisProfile.GOLD
    assert equity.state.config.profile is AnalysisProfile.INDIA_EQUITY
    assert index.state.config.profile is AnalysisProfile.INDIA_INDEX
    assert index.state.config.session_timezone == equity.state.config.session_timezone
    assert (
        index.state.config.breakout_penetration_atr != equity.state.config.breakout_penetration_atr
    )


def swing(
    identifier: str,
    swing_type: SwingType,
    structure_class: StructureClass,
    price: int,
    pivot_index: int,
    confirmed_index: int,
    label: SwingLabel = SwingLabel.UNCLASSIFIED,
) -> SwingPoint:
    return SwingPoint(
        id=identifier,
        instrument="XAUUSD",
        timeframe=Timeframe.M5,
        price=Decimal(price),
        swing_type=swing_type,
        pivot_timestamp=candle(pivot_index, price).timestamp,
        confirmed_at=candle(confirmed_index, price).timestamp,
        detected_at=candle(confirmed_index, price).received_at,
        structure_class=structure_class,
        label=label,
        strength=75,
        atr=Decimal(2),
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
    )


def test_wick_does_not_create_bos_and_close_does() -> None:
    reference = swing("high", SwingType.HIGH, StructureClass.EXTERNAL, 100, 1, 2)
    config = replace(get_engine_config(AnalysisProfile.GOLD), bos_penetration_atr=Decimal("0.1"))
    wick = candle(3, 99, high=104, low=98)
    assert not detect_structure_events(
        [wick],
        Decimal(2),
        [reference],
        set(),
        ExternalStructure.BULLISH,
        InternalStructure.NEUTRAL,
        config,
    )
    close_break = candle(4, 103, high=104, low=99)
    events = detect_structure_events(
        [close_break],
        Decimal(2),
        [reference],
        set(),
        ExternalStructure.BULLISH,
        InternalStructure.NEUTRAL,
        config,
    )
    assert [event.event_type for event in events] == [StructureEventType.BULLISH_BOS]
    assert events[0].broken_swing_id == reference.id
    assert reference.confirmed_at < events[0].confirmed_at


def test_bos_and_choch_cannot_reference_future_confirmation() -> None:
    future_reference = swing("future-high", SwingType.HIGH, StructureClass.EXTERNAL, 100, 2, 6)
    break_candle = candle(4, 103, high=104, low=99)
    events = detect_structure_events(
        [break_candle],
        Decimal(2),
        [future_reference],
        set(),
        ExternalStructure.BEARISH,
        InternalStructure.BEARISH,
        get_engine_config(AnalysisProfile.GOLD),
    )
    assert events == []


@pytest.mark.parametrize(
    ("direction", "structure_class", "external", "internal", "expected"),
    [
        (
            "up",
            StructureClass.EXTERNAL,
            ExternalStructure.BEARISH,
            InternalStructure.BEARISH,
            StructureEventType.BULLISH_EXTERNAL_CHOCH,
        ),
        (
            "down",
            StructureClass.EXTERNAL,
            ExternalStructure.BULLISH,
            InternalStructure.BULLISH,
            StructureEventType.BEARISH_EXTERNAL_CHOCH,
        ),
        (
            "up",
            StructureClass.INTERNAL,
            ExternalStructure.BEARISH,
            InternalStructure.BEARISH,
            StructureEventType.BULLISH_INTERNAL_CHOCH,
        ),
        (
            "down",
            StructureClass.INTERNAL,
            ExternalStructure.BULLISH,
            InternalStructure.BULLISH,
            StructureEventType.BEARISH_INTERNAL_CHOCH,
        ),
    ],
)
def test_internal_and_external_choch_are_distinct(
    direction: str,
    structure_class: StructureClass,
    external: ExternalStructure,
    internal: InternalStructure,
    expected: StructureEventType,
) -> None:
    high_side = direction == "up"
    reference = swing(
        "reference",
        SwingType.HIGH if high_side else SwingType.LOW,
        structure_class,
        100,
        1,
        2,
    )
    break_candle = candle(4, 103 if high_side else 97, high=104, low=96)
    config = replace(get_engine_config(AnalysisProfile.GOLD), bos_penetration_atr=Decimal("0.1"))
    events = detect_structure_events(
        [break_candle], Decimal(2), [reference], set(), external, internal, config
    )
    assert events[0].event_type is expected


def level(
    source: LiquiditySource,
    reference: int,
    confirmed_index: int = 2,
) -> LiquidityLevel:
    price = Decimal(reference)
    return LiquidityLevel(
        id=f"level-{source.value}",
        instrument="XAUUSD",
        timeframe=Timeframe.M5,
        source_type=source,
        lower_bound=price - Decimal("0.1"),
        upper_bound=price + Decimal("0.1"),
        reference_price=price,
        strength=70,
        touch_count=1,
        first_seen_at=candle(1, reference).timestamp,
        last_seen_at=candle(confirmed_index, reference).timestamp,
        confirmed_at=candle(confirmed_index, reference).timestamp,
        status=LiquidityStatus.ACTIVE,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        metadata={},
    )


def test_equal_level_requires_second_confirmed_touch() -> None:
    config = get_engine_config(AnalysisProfile.GOLD)
    first = swing("first", SwingType.HIGH, StructureClass.EXTERNAL, 100, 1, 2)
    second = swing("second", SwingType.HIGH, StructureClass.EXTERNAL, 100, 4, 5, SwingLabel.EQH)
    assert update_equal_level(first, [first], [], Decimal(2), Decimal("0.01"), config) is None
    equal = update_equal_level(second, [first, second], [], Decimal(2), Decimal("0.01"), config)
    assert equal is not None
    assert equal.source_type is LiquiditySource.EQUAL_HIGHS
    assert equal.touch_count == 2
    assert equal.confirmed_at == second.confirmed_at


def test_equal_low_requires_second_confirmed_touch() -> None:
    config = get_engine_config(AnalysisProfile.GOLD)
    first = swing("first-low", SwingType.LOW, StructureClass.EXTERNAL, 100, 1, 2)
    second = swing("second-low", SwingType.LOW, StructureClass.EXTERNAL, 100, 4, 5, SwingLabel.EQL)
    assert update_equal_level(first, [first], [], Decimal(2), Decimal("0.01"), config) is None
    equal = update_equal_level(second, [first, second], [], Decimal(2), Decimal("0.01"), config)
    assert equal is not None
    assert equal.source_type is LiquiditySource.EQUAL_LOWS
    assert equal.touch_count == 2
    assert equal.confirmed_at == second.confirmed_at


def test_previous_day_and_week_levels_use_session_boundaries() -> None:
    config = get_engine_config(AnalysisProfile.GOLD)
    tracker = CalendarLevelTracker(config, Decimal("0.01"))
    friday = candle(0, 100).model_copy(update={"timestamp": datetime(2025, 1, 10, 22, tzinfo=UTC)})
    tracker.update(friday, Decimal(2))
    saturday = friday.model_copy(
        update={
            "timestamp": datetime(2025, 1, 11, 1, tzinfo=UTC),
            "high": Decimal(104),
            "low": Decimal(99),
            "close": Decimal(103),
        }
    )
    daily = tracker.update(saturday, Decimal(2))
    assert {item.source_type for item in daily} >= {
        LiquiditySource.PREVIOUS_DAY_HIGH,
        LiquiditySource.PREVIOUS_DAY_LOW,
        LiquiditySource.PREVIOUS_DAY_OPEN,
        LiquiditySource.PREVIOUS_DAY_CLOSE,
    }
    monday = saturday.model_copy(update={"timestamp": datetime(2025, 1, 13, 1, tzinfo=UTC)})
    weekly = tracker.update(monday, Decimal(2))
    assert {item.source_type for item in weekly} >= {
        LiquiditySource.PREVIOUS_WEEK_HIGH,
        LiquiditySource.PREVIOUS_WEEK_LOW,
    }


def test_session_extremes_only_reference_prior_candle_information() -> None:
    tracker = CalendarLevelTracker(get_engine_config(AnalysisProfile.GOLD), Decimal("0.01"))
    first = candle(0, 100, high=102, low=98)
    assert tracker.update(first, Decimal(2)) == []
    second = candle(1, 101, high=103, low=99)
    levels = tracker.update(second, Decimal(2))
    session = {
        item.source_type: item
        for item in levels
        if item.source_type in {LiquiditySource.SESSION_HIGH, LiquiditySource.SESSION_LOW}
    }
    assert session[LiquiditySource.SESSION_HIGH].reference_price == first.high
    assert session[LiquiditySource.SESSION_LOW].reference_price == first.low
    assert all(item.confirmed_at == first.timestamp for item in session.values())
    assert all(item.confirmed_at < second.timestamp for item in session.values())


@pytest.mark.parametrize(
    ("source", "event_name"),
    [
        (LiquiditySource.PREVIOUS_DAY_HIGH, "BUY_SIDE_SWEEP"),
        (LiquiditySource.PREVIOUS_DAY_LOW, "SELL_SIDE_SWEEP"),
    ],
)
def test_sweep_requires_preexisting_level_and_tracks_reclaim(
    source: LiquiditySource, event_name: str
) -> None:
    config = replace(get_engine_config(AnalysisProfile.GOLD), sweep_excursion_atr=Decimal("0.05"))
    reference = level(source, 100, confirmed_index=3)
    same_time = candle(3, 100, high=103, low=97)
    _, early = evaluate_liquidity(same_time, 3, [reference], Decimal(2), config)
    assert early == []
    event_candle = candle(4, 100, high=103, low=97)
    updated, events = evaluate_liquidity(event_candle, 4, [reference], Decimal(2), config)
    assert events[0].event_type.value == event_name
    assert events[0].reclaimed is True
    assert updated[0].status is LiquidityStatus.RECLAIMED


def test_sweep_without_reclaim_can_reclaim_later_or_fail() -> None:
    config = replace(get_engine_config(AnalysisProfile.GOLD), reclaim_window_bars=1)
    reference = level(LiquiditySource.PREVIOUS_DAY_HIGH, 100)
    pending_candle = candle(3, 102, high=103, low=100)
    pending_levels, events = evaluate_liquidity(pending_candle, 3, [reference], Decimal(2), config)
    assert events[0].status is LiquidityStatus.RECLAIM_PENDING
    reclaimed_levels, reclaim = evaluate_liquidity(
        candle(4, 99, high=101, low=98), 4, pending_levels, Decimal(2), config
    )
    assert reclaim[0].status is LiquidityStatus.RECLAIMED
    assert reclaimed_levels[0].status is LiquidityStatus.RECLAIMED
    failed_levels, _ = evaluate_liquidity(pending_candle, 3, [reference], Decimal(2), config)
    final_levels, failed = evaluate_liquidity(
        candle(5, 103, high=104, low=101), 5, failed_levels, Decimal(2), config
    )
    assert failed[0].status is LiquidityStatus.FAILED_RECLAIM
    assert final_levels[0].status is LiquidityStatus.FAILED_RECLAIM


@pytest.mark.parametrize(
    ("source", "close", "expected"),
    [
        (LiquiditySource.PREVIOUS_DAY_HIGH, 103, BreakoutState.BREAKOUT_CONFIRMED),
        (LiquiditySource.PREVIOUS_DAY_LOW, 97, BreakoutState.BREAKDOWN_CONFIRMED),
    ],
)
def test_breakout_and_breakdown_confirmation(
    source: LiquiditySource, close: int, expected: BreakoutState
) -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD), breakout_penetration_atr=Decimal("0.1")
    )
    event_candle = candle(4, close, high=104, low=96)
    events = evaluate_breakouts(
        [event_candle], 4, [level(source, 100)], [], Decimal(2), ExternalStructure.BULLISH, config
    )
    assert events[0].state is expected
    assert "flow confirmation" in events[0].missing_components
    assert events[0].acceptance in {AcceptanceState.ACCEPTED_ABOVE, AcceptanceState.ACCEPTED_BELOW}


def test_failed_breakout_and_retest_hold_fail_are_chronological() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD), breakout_penetration_atr=Decimal("0.5")
    )
    resistance = level(LiquiditySource.PREVIOUS_DAY_HIGH, 100)
    pending = evaluate_breakouts(
        [candle(3, "100.3", high=101, low=99)],
        3,
        [resistance],
        [],
        Decimal(2),
        ExternalStructure.NEUTRAL,
        config,
    )
    assert pending[0].state is BreakoutState.BREAKOUT_PENDING
    failed = evaluate_breakouts(
        [candle(4, 99, high=100, low=98)],
        4,
        [resistance],
        pending,
        Decimal(2),
        ExternalStructure.NEUTRAL,
        config,
    )
    assert failed[0].state is BreakoutState.FAILED_BREAKOUT
    confirmed_config = replace(config, breakout_penetration_atr=Decimal("0.1"))
    confirmed = evaluate_breakouts(
        [candle(3, 103, high=104, low=99)],
        3,
        [resistance],
        [],
        Decimal(2),
        ExternalStructure.BULLISH,
        confirmed_config,
    )
    hold = evaluate_breakouts(
        [candle(4, 101, high=103, low=100)],
        4,
        [resistance],
        confirmed,
        Decimal(2),
        ExternalStructure.BULLISH,
        confirmed_config,
    )
    fail = evaluate_breakouts(
        [candle(4, 99, high=102, low=98)],
        4,
        [resistance],
        confirmed,
        Decimal(2),
        ExternalStructure.BULLISH,
        confirmed_config,
    )
    assert hold[0].state is BreakoutState.RETEST_HOLD
    assert fail[0].state is BreakoutState.RETEST_FAIL
    assert hold[0].confirmed_at > confirmed[0].confirmed_at


def test_failed_breakdown_is_rejected_below() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD), breakout_penetration_atr=Decimal("0.5")
    )
    support = level(LiquiditySource.PREVIOUS_DAY_LOW, 100)
    pending = evaluate_breakouts(
        [candle(3, "99.7", high=101, low=99)],
        3,
        [support],
        [],
        Decimal(2),
        ExternalStructure.NEUTRAL,
        config,
    )
    assert pending[0].state is BreakoutState.BREAKDOWN_PENDING
    failed = evaluate_breakouts(
        [candle(4, 101, high=102, low=99)],
        4,
        [support],
        pending,
        Decimal(2),
        ExternalStructure.NEUTRAL,
        config,
    )
    assert failed[0].state is BreakoutState.FAILED_BREAKDOWN
    assert failed[0].acceptance is AcceptanceState.REJECTED_BELOW


def test_retest_pending_transitions_to_hold_without_repainting() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD), breakout_penetration_atr=Decimal("0.1")
    )
    resistance = level(LiquiditySource.PREVIOUS_DAY_HIGH, 100)
    confirmed = evaluate_breakouts(
        [candle(3, 103, high=104, low=99)],
        3,
        [resistance],
        [],
        Decimal(2),
        ExternalStructure.BULLISH,
        config,
    )
    pending = evaluate_breakouts(
        [candle(4, 103, high=104, low=102)],
        4,
        [resistance],
        confirmed,
        Decimal(2),
        ExternalStructure.BULLISH,
        config,
    )
    assert pending[0].state is BreakoutState.RETEST_PENDING
    held = evaluate_breakouts(
        [candle(5, 101, high=103, low=100)],
        5,
        [resistance],
        [*confirmed, *pending],
        Decimal(2),
        ExternalStructure.BULLISH,
        config,
    )
    assert held[0].state is BreakoutState.RETEST_HOLD
    assert confirmed[0].confirmed_at < pending[0].confirmed_at < held[0].confirmed_at


@pytest.mark.parametrize(
    ("atr_values", "prices", "external", "expected"),
    [
        (
            [Decimal(2)] * 40,
            list(range(100, 140)),
            ExternalStructure.BULLISH,
            RegimeType.TRENDING_UP,
        ),
        (
            [Decimal(2)] * 40,
            list(range(140, 100, -1)),
            ExternalStructure.BEARISH,
            RegimeType.TRENDING_DOWN,
        ),
        ([Decimal(2)] * 40, [100, 101] * 20, ExternalStructure.RANGE, RegimeType.RANGING),
        (
            [Decimal(4)] * 35 + [Decimal(1)] * 5,
            list(range(100, 140)),
            ExternalStructure.BULLISH,
            RegimeType.COMPRESSION,
        ),
        (
            [Decimal(1)] * 35 + [Decimal(4)] * 5,
            list(range(100, 140)),
            ExternalStructure.BULLISH,
            RegimeType.EXPANSION,
        ),
        (
            [Decimal(1)] * 39 + [Decimal(2)],
            [100, 101] * 20,
            ExternalStructure.NEUTRAL,
            RegimeType.HIGH_VOLATILITY,
        ),
        (
            [Decimal(2)] * 39 + [Decimal(1)],
            [100, 101] * 20,
            ExternalStructure.NEUTRAL,
            RegimeType.LOW_VOLATILITY,
        ),
    ],
)
def test_regime_categories(
    atr_values: list[Decimal],
    prices: list[int],
    external: ExternalStructure,
    expected: RegimeType,
) -> None:
    result = calculate_regime(candles(prices), atr_values, external, 40)
    assert result.regime is expected


def snapshot_for(
    timeframe: Timeframe, external: ExternalStructure, internal: InternalStructure
) -> MarketStructureSnapshot:
    return MarketStructureSnapshot(
        instrument="XAUUSD",
        timeframe=timeframe,
        as_of=START,
        engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
        profile=AnalysisProfile.GOLD.value,
        external_structure=external,
        internal_structure=internal,
        regime=RegimeType.TRANSITION,
        swings=[],
        structure_events=[],
        liquidity_levels=[],
        liquidity_events=[],
        breakout_events=[],
        last_bos=None,
        last_choch=None,
        breakout_state=BreakoutState.NONE,
        freshness=Freshness.HISTORICAL,
        data_quality=DataQuality.VALID,
    )


def test_multi_timeframe_hierarchy_is_not_averaged() -> None:
    snapshots = {
        Timeframe.W1: snapshot_for(
            Timeframe.W1, ExternalStructure.BULLISH, InternalStructure.BULLISH
        ),
        Timeframe.D1: snapshot_for(
            Timeframe.D1, ExternalStructure.BULLISH, InternalStructure.BULLISH
        ),
        Timeframe.H4: snapshot_for(
            Timeframe.H4, ExternalStructure.BULLISH, InternalStructure.BULLISH
        ),
        Timeframe.H1: snapshot_for(
            Timeframe.H1, ExternalStructure.BULLISH, InternalStructure.PULLBACK
        ),
        Timeframe.M15: snapshot_for(
            Timeframe.M15, ExternalStructure.BEARISH, InternalStructure.BEARISH
        ),
        Timeframe.M5: snapshot_for(
            Timeframe.M5, ExternalStructure.BULLISH, InternalStructure.RECOVERY
        ),
    }
    result = build_multi_timeframe_state("XAUUSD", snapshots)
    assert result.higher_timeframe == "BULLISH"
    assert result.intraday in {"BEARISH", "PULLBACK"}
    assert result.lower_timeframe == "RECOVERY"
    assert result.alignment == "PARTIAL"
    assert "correcting" in result.summary


def test_invalid_and_stale_candles_preserve_last_valid_structure() -> None:
    config = replace(get_engine_config(AnalysisProfile.GOLD), pivot_left_bars=1, pivot_right_bars=1)
    engine = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    valid = engine.replay(candles([10, 12, 11]))
    swing_ids = [item.id for item in valid.swings]
    invalid = engine.process_candle(candle(3, 13, quality=DataQuality.INVALID))
    assert [item.id for item in invalid.swings] == swing_ids
    assert invalid.available is False
    assert invalid.unavailable_reason == "INVALID_CANDLE"
    stale = engine.process_candle(candle(4, 14, freshness=Freshness.STALE))
    assert [item.id for item in stale.swings] == swing_ids
    assert stale.freshness is Freshness.STALE
    assert stale.available is False
    assert stale.unavailable_reason == "STALE_OR_UNAVAILABLE_CANDLE"


def test_incremental_prefix_matches_batch_and_replay_is_deterministic() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD),
        pivot_left_bars=1,
        pivot_right_bars=1,
        minimum_swing_atr=Decimal("0.1"),
    )
    sequence = candles([10, 12, 11, 15, 13, 17, 14, 16, 12, 18, 15])
    incremental = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    for end, item in enumerate(sequence, start=1):
        prefix_snapshot = incremental.process_candle(item)
        batch = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
        batch_snapshot = batch.replay(sequence[:end])
        assert prefix_snapshot.model_dump(mode="json") == batch_snapshot.model_dump(mode="json")
        assert all(
            event.confirmed_at <= item.timestamp for event in prefix_snapshot.structure_events
        )
        assert all(
            level.confirmed_at <= item.timestamp for level in prefix_snapshot.liquidity_levels
        )
    repeat = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    assert repeat.replay(sequence).model_dump(mode="json") == incremental.snapshot().model_dump(
        mode="json"
    )


def test_incremental_replay_performance_is_bounded() -> None:
    config = replace(
        get_engine_config(AnalysisProfile.GOLD),
        pivot_left_bars=2,
        pivot_right_bars=2,
        minimum_swing_atr=Decimal("0.2"),
    )
    sequence = candles([100 + ((index % 24) - 12) for index in range(1_000)])
    engine = MarketStructureEngine("XAUUSD", Timeframe.M5, config, Decimal("0.01"))
    started = perf_counter()
    engine.replay(sequence)
    elapsed = perf_counter() - started
    assert engine.processed_candles == 1_000
    assert elapsed < 5
    assert engine.last_processing_ms < 100
