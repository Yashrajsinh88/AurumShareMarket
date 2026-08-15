from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataQuality, Freshness, Timeframe


class EngineModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class SwingType(StrEnum):
    HIGH = "SWING_HIGH"
    LOW = "SWING_LOW"


class StructureClass(StrEnum):
    INTERNAL = "INTERNAL"
    EXTERNAL = "EXTERNAL"


class SwingLabel(StrEnum):
    HH = "HH"
    HL = "HL"
    LH = "LH"
    LL = "LL"
    EQH = "EQH"
    EQL = "EQL"
    UNCLASSIFIED = "UNCLASSIFIED"


class ExternalStructure(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    TRANSITION = "TRANSITION"
    RANGE = "RANGE"
    INSUFFICIENT = "INSUFFICIENT_STRUCTURE"


class InternalStructure(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    PULLBACK = "PULLBACK"
    RECOVERY = "RECOVERY"
    TRANSITION = "TRANSITION"
    RANGE = "RANGE"
    INSUFFICIENT = "INSUFFICIENT_STRUCTURE"


class StructureEventType(StrEnum):
    BULLISH_BOS = "BULLISH_BOS"
    BEARISH_BOS = "BEARISH_BOS"
    BULLISH_INTERNAL_CHOCH = "BULLISH_INTERNAL_CHOCH"
    BEARISH_INTERNAL_CHOCH = "BEARISH_INTERNAL_CHOCH"
    BULLISH_EXTERNAL_CHOCH = "BULLISH_EXTERNAL_CHOCH"
    BEARISH_EXTERNAL_CHOCH = "BEARISH_EXTERNAL_CHOCH"


class LiquiditySource(StrEnum):
    PREVIOUS_DAY_HIGH = "PDH"
    PREVIOUS_DAY_LOW = "PDL"
    PREVIOUS_DAY_OPEN = "PDO"
    PREVIOUS_DAY_CLOSE = "PDC"
    PREVIOUS_WEEK_HIGH = "PWH"
    PREVIOUS_WEEK_LOW = "PWL"
    EQUAL_HIGHS = "EQH"
    EQUAL_LOWS = "EQL"
    EXTERNAL_SWING_HIGH = "EXTERNAL_SWING_HIGH"
    EXTERNAL_SWING_LOW = "EXTERNAL_SWING_LOW"
    SESSION_HIGH = "SESSION_HIGH"
    SESSION_LOW = "SESSION_LOW"


class LiquidityStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SWEPT = "SWEPT"
    RECLAIM_PENDING = "RECLAIM_PENDING"
    RECLAIMED = "RECLAIMED"
    FAILED_RECLAIM = "FAILED_RECLAIM"
    INVALIDATED = "INVALIDATED"


class LiquidityEventType(StrEnum):
    BUY_SIDE_SWEEP = "BUY_SIDE_SWEEP"
    SELL_SIDE_SWEEP = "SELL_SIDE_SWEEP"
    LIQUIDITY_RECLAIM = "LIQUIDITY_RECLAIM"
    FAILED_RECLAIM = "FAILED_RECLAIM"


class BreakoutState(StrEnum):
    NONE = "NONE"
    BREAKOUT_PENDING = "BREAKOUT_PENDING"
    BREAKOUT_CONFIRMED = "BREAKOUT_CONFIRMED"
    BREAKDOWN_PENDING = "BREAKDOWN_PENDING"
    BREAKDOWN_CONFIRMED = "BREAKDOWN_CONFIRMED"
    FAILED_BREAKOUT = "FAILED_BREAKOUT"
    FAILED_BREAKDOWN = "FAILED_BREAKDOWN"
    RETEST_PENDING = "RETEST_PENDING"
    RETEST_HOLD = "RETEST_HOLD"
    RETEST_FAIL = "RETEST_FAIL"


class AcceptanceState(StrEnum):
    ACCEPTED_ABOVE = "ACCEPTED_ABOVE"
    ACCEPTED_BELOW = "ACCEPTED_BELOW"
    REJECTED_ABOVE = "REJECTED_ABOVE"
    REJECTED_BELOW = "REJECTED_BELOW"
    PENDING = "PENDING"


class RegimeType(StrEnum):
    TRENDING_UP = "TRENDING_UP"
    TRENDING_DOWN = "TRENDING_DOWN"
    RANGING = "RANGING"
    COMPRESSION = "COMPRESSION"
    EXPANSION = "EXPANSION"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    TRANSITION = "TRANSITION"


class SwingPoint(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    price: Decimal
    swing_type: SwingType
    pivot_timestamp: datetime
    confirmed_at: datetime
    detected_at: datetime
    structure_class: StructureClass
    label: SwingLabel
    strength: int = Field(ge=0, le=100)
    atr: Decimal
    engine_version: str


class StructureEvent(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    event_type: StructureEventType
    structure_class: StructureClass
    broken_swing_id: str
    broken_level: Decimal
    break_close: Decimal
    penetration_atr: Decimal
    relative_volume: Decimal | None
    acceptance: AcceptanceState
    quality: int = Field(ge=0, le=100)
    occurred_at: datetime
    confirmed_at: datetime
    engine_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class LiquidityLevel(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    source_type: LiquiditySource
    lower_bound: Decimal
    upper_bound: Decimal
    reference_price: Decimal
    strength: int = Field(ge=0, le=100)
    touch_count: int = Field(ge=1)
    first_seen_at: datetime
    last_seen_at: datetime
    confirmed_at: datetime
    status: LiquidityStatus
    engine_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class LiquidityEvent(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    event_type: LiquidityEventType
    level_id: str
    level_type: LiquiditySource
    level: Decimal
    extreme: Decimal
    status: LiquidityStatus
    reclaimed: bool
    strength: int = Field(ge=0, le=100)
    occurred_at: datetime
    confirmed_at: datetime
    engine_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class BreakoutEvent(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    state: BreakoutState
    level_id: str
    level: Decimal
    close: Decimal
    penetration_atr: Decimal
    acceptance: AcceptanceState
    quality: int = Field(ge=0, le=100)
    available_components: list[str]
    missing_components: list[str]
    occurred_at: datetime
    confirmed_at: datetime
    engine_version: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegimeState(EngineModel):
    id: str
    instrument: str
    timeframe: Timeframe
    regime: RegimeType
    atr_percentile: Decimal | None
    directional_efficiency: Decimal | None
    range_atr: Decimal | None
    as_of: datetime
    engine_version: str


class MarketStructureSnapshot(EngineModel):
    instrument: str
    timeframe: Timeframe
    as_of: datetime
    engine_version: str
    profile: str
    external_structure: ExternalStructure
    internal_structure: InternalStructure
    regime: RegimeType
    swings: list[SwingPoint]
    structure_events: list[StructureEvent]
    liquidity_levels: list[LiquidityLevel]
    liquidity_events: list[LiquidityEvent]
    breakout_events: list[BreakoutEvent]
    last_bos: StructureEvent | None
    last_choch: StructureEvent | None
    breakout_state: BreakoutState
    freshness: Freshness
    data_quality: DataQuality
    available: bool = True
    unavailable_reason: str | None = None


class MultiTimeframeState(EngineModel):
    instrument: str
    as_of: datetime
    engine_version: str
    structure: dict[Timeframe, str]
    higher_timeframe: str
    intraday: str
    lower_timeframe: str
    alignment: str
    summary: str
    freshness: Freshness
    data_quality: DataQuality
