from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.engines.market_structure.atr import true_range, update_atr
from app.engines.market_structure.breakout import evaluate_breakouts
from app.engines.market_structure.config import EngineConfig
from app.engines.market_structure.levels import (
    CalendarLevelTracker,
    level_from_external_swing,
    update_equal_level,
)
from app.engines.market_structure.liquidity import evaluate_liquidity
from app.engines.market_structure.regime import calculate_regime
from app.engines.market_structure.schemas import (
    BreakoutEvent,
    BreakoutState,
    ExternalStructure,
    InternalStructure,
    LiquidityEvent,
    LiquidityLevel,
    MarketStructureSnapshot,
    RegimeState,
    StructureEvent,
    StructureEventType,
    SwingPoint,
)
from app.engines.market_structure.structure import derive_structure, detect_structure_events
from app.engines.market_structure.swings import detect_confirmed_swings
from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle


@dataclass(slots=True)
class IncrementalMarketState:
    instrument: str
    timeframe: Timeframe
    config: EngineConfig
    tick_size: Decimal
    candles: list[NormalizedCandle] = field(default_factory=list)
    true_ranges: list[Decimal] = field(default_factory=list)
    atr_values: list[Decimal] = field(default_factory=list)
    swings: list[SwingPoint] = field(default_factory=list)
    structure_events: list[StructureEvent] = field(default_factory=list)
    liquidity_levels: list[LiquidityLevel] = field(default_factory=list)
    liquidity_events: list[LiquidityEvent] = field(default_factory=list)
    breakout_events: list[BreakoutEvent] = field(default_factory=list)
    regimes: list[RegimeState] = field(default_factory=list)
    broken_swing_ids: set[str] = field(default_factory=set)
    external_structure: ExternalStructure = ExternalStructure.INSUFFICIENT
    internal_structure: InternalStructure = InternalStructure.INSUFFICIENT
    freshness: Freshness = Freshness.UNAVAILABLE
    data_quality: DataQuality = DataQuality.UNAVAILABLE
    unavailable_reason: str | None = None
    calendar_levels: CalendarLevelTracker = field(init=False)

    def __post_init__(self) -> None:
        self.calendar_levels = CalendarLevelTracker(self.config, self.tick_size)

    def _replace_level(self, level: LiquidityLevel) -> None:
        for index, existing in enumerate(self.liquidity_levels):
            if existing.id == level.id:
                self.liquidity_levels[index] = level
                return
        self.liquidity_levels.append(level)

    def _preserved_snapshot(self, candle: NormalizedCandle, reason: str) -> MarketStructureSnapshot:
        self.freshness = candle.freshness
        self.data_quality = candle.quality
        self.unavailable_reason = reason
        if not self.candles:
            self.candles.append(candle)
        return self.snapshot(available=False)

    def process(self, candle: NormalizedCandle) -> MarketStructureSnapshot:
        if candle.instrument != self.instrument or candle.timeframe is not self.timeframe:
            raise ValueError("candle does not match incremental state")
        if candle.quality is DataQuality.INVALID:
            return self._preserved_snapshot(candle, "INVALID_CANDLE")
        if candle.freshness in {Freshness.STALE, Freshness.UNAVAILABLE}:
            return self._preserved_snapshot(candle, "STALE_OR_UNAVAILABLE_CANDLE")
        if self.candles and candle.timestamp < self.candles[-1].timestamp:
            raise ValueError("candle timestamp reversal would repaint structure")
        if self.candles and candle.timestamp == self.candles[-1].timestamp:
            if candle == self.candles[-1]:
                return self.snapshot()
            raise ValueError("mutating an already processed candle is not allowed")

        previous_close = self.candles[-1].close if self.candles else None
        current_range = true_range(candle, previous_close)
        current_atr = update_atr(
            self.true_ranges,
            self.atr_values[-1] if self.atr_values else None,
            current_range,
            self.config.atr_period,
        )
        self.candles.append(candle)
        self.true_ranges.append(current_range)
        self.atr_values.append(current_atr)
        self.freshness = candle.freshness
        self.data_quality = candle.quality
        self.unavailable_reason = None

        for level in self.calendar_levels.update(candle, current_atr):
            self._replace_level(level)

        confirmed = detect_confirmed_swings(
            self.candles,
            self.atr_values,
            self.swings,
            self.config,
            self.tick_size,
        )
        for swing in confirmed:
            self.swings.append(swing)
            external_level = level_from_external_swing(
                swing, current_atr, self.tick_size, self.config
            )
            if external_level is not None:
                self._replace_level(external_level)
            equal_level = update_equal_level(
                swing,
                self.swings,
                self.liquidity_levels,
                current_atr,
                self.tick_size,
                self.config,
            )
            if equal_level is not None:
                self._replace_level(equal_level)

        prior_external = self.external_structure
        prior_internal = self.internal_structure
        self.external_structure, self.internal_structure = derive_structure(self.swings)
        structure_events = detect_structure_events(
            self.candles,
            current_atr,
            self.swings,
            self.broken_swing_ids,
            prior_external,
            prior_internal,
            self.config,
        )
        self.structure_events.extend(structure_events)
        self.broken_swing_ids.update(event.broken_swing_id for event in structure_events)

        breakout_events = evaluate_breakouts(
            self.candles,
            len(self.candles) - 1,
            self.liquidity_levels,
            self.breakout_events,
            current_atr,
            self.external_structure,
            self.config,
        )
        self.breakout_events.extend(breakout_events)

        self.liquidity_levels, liquidity_events = evaluate_liquidity(
            candle,
            len(self.candles) - 1,
            self.liquidity_levels,
            current_atr,
            self.config,
        )
        self.liquidity_events.extend(liquidity_events)
        self.regimes.append(
            calculate_regime(
                self.candles,
                self.atr_values,
                self.external_structure,
                self.config.regime_lookback,
            )
        )
        return self.snapshot()

    def snapshot(self, available: bool = True) -> MarketStructureSnapshot:
        if not self.candles:
            raise ValueError("cannot snapshot an empty engine state")
        bos_types = {StructureEventType.BULLISH_BOS, StructureEventType.BEARISH_BOS}
        choch_types = set(StructureEventType) - bos_types
        last_bos = next(
            (event for event in reversed(self.structure_events) if event.event_type in bos_types),
            None,
        )
        last_choch = next(
            (event for event in reversed(self.structure_events) if event.event_type in choch_types),
            None,
        )
        breakout_state = (
            self.breakout_events[-1].state if self.breakout_events else BreakoutState.NONE
        )
        regime = (
            self.regimes[-1].regime
            if self.regimes
            else calculate_regime(
                self.candles,
                self.atr_values,
                self.external_structure,
                self.config.regime_lookback,
            ).regime
        )
        return MarketStructureSnapshot(
            instrument=self.instrument,
            timeframe=self.timeframe,
            as_of=self.candles[-1].timestamp,
            engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
            profile=self.config.profile.value,
            external_structure=self.external_structure,
            internal_structure=self.internal_structure,
            regime=regime,
            swings=self.swings[-80:],
            structure_events=self.structure_events[-80:],
            liquidity_levels=self.liquidity_levels[-120:],
            liquidity_events=self.liquidity_events[-80:],
            breakout_events=self.breakout_events[-80:],
            last_bos=last_bos,
            last_choch=last_choch,
            breakout_state=breakout_state,
            freshness=self.freshness,
            data_quality=self.data_quality,
            available=available and self.unavailable_reason is None,
            unavailable_reason=self.unavailable_reason,
        )
