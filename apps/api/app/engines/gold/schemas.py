from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.engines.market_structure.schemas import (
    BreakoutEvent,
    LiquidityEvent,
    LiquidityLevel,
    MarketStructureSnapshot,
    MultiTimeframeState,
)
from app.schemas.common import DataQuality, Freshness
from app.schemas.market_data import NormalizedQuote


class GoldModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class Availability(StrEnum):
    AVAILABLE = "AVAILABLE"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"


class SessionName(StrEnum):
    ASIA = "ASIA"
    LONDON = "LONDON"
    NEW_YORK = "NEW_YORK"


class SessionStatus(StrEnum):
    UPCOMING = "UPCOMING"
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    UNAVAILABLE = "UNAVAILABLE"


class EventImportance(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class EconomicEventStatus(StrEnum):
    UPCOMING = "UPCOMING"
    LIVE = "LIVE"
    RELEASED = "RELEASED"
    CANCELLED = "CANCELLED"


class EventModeStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    UNAVAILABLE = "UNAVAILABLE"


class EvidenceQuality(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT = "INSUFFICIENT"


class AnalysisAction(StrEnum):
    BUY_CANDIDATE = "BUY_CANDIDATE"
    SELL_CANDIDATE = "SELL_CANDIDATE"
    WAIT = "WAIT"
    SETUP_FORMING = "SETUP_FORMING"
    NO_SETUP = "NO_SETUP"


class GenerationMode(StrEnum):
    DETERMINISTIC = "DETERMINISTIC"
    AI_PROVIDER = "AI_PROVIDER"


class AIStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class CapabilityState(GoldModel):
    capability: str
    scope: str
    availability: Availability
    source: str | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    as_of: datetime
    reason: str | None = None


class GoldSessionState(GoldModel):
    session: SessionName
    venue_timezone: str
    venue_date: date
    starts_at: datetime
    ends_at: datetime
    status: SessionStatus
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    close: Decimal | None = None
    range: Decimal | None = None
    candle_count: int = Field(default=0, ge=0)
    sweep_events: list[str] = Field(default_factory=list)
    breakout_events: list[str] = Field(default_factory=list)
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE


class GoldSessionsSnapshot(GoldModel):
    instrument: str = "XAUUSD"
    as_of: datetime
    engine_version: str
    sessions: list[GoldSessionState]
    freshness: Freshness
    quality: DataQuality


class MacroObservation(GoldModel):
    code: str
    label: str
    available: bool
    value: Decimal | None = None
    change: Decimal | None = None
    unit: str | None = None
    frequency: str | None = None
    source: str | None = None
    observed_at: datetime | None = None
    received_at: datetime | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class GoldMacroState(GoldModel):
    as_of: datetime
    availability: Availability
    state: str
    components: list[MacroObservation]
    limitations: list[str] = Field(default_factory=list)


class EconomicEvent(GoldModel):
    id: str
    name: str
    category: str
    scheduled_at: datetime
    importance: EventImportance
    previous: Decimal | None = None
    consensus: Decimal | None = None
    actual: Decimal | None = None
    affected_assets: list[str]
    status: EconomicEventStatus
    source: str
    freshness: Freshness
    quality: DataQuality
    metadata: dict[str, Any] = Field(default_factory=dict)


class EconomicEventCalendar(GoldModel):
    as_of: datetime
    availability: Availability
    events: list[EconomicEvent]
    source: str | None = None
    reason: str | None = None


class EventModeState(GoldModel):
    status: EventModeStatus
    as_of: datetime
    next_event: EconomicEvent | None = None
    minutes_until: int | None = None
    market_condition: str | None = None
    breakout_reliability: str
    reason: str


class StructuralLiquidityContext(GoldModel):
    scope: str = "STRUCTURAL_LIQUIDITY"
    nearest_above: LiquidityLevel | None = None
    nearest_below: LiquidityLevel | None = None
    recent_sweep: LiquidityEvent | None = None


class GoldBreakoutContext(GoldModel):
    state: str
    quality: int | None = Field(default=None, ge=0, le=100)
    event: BreakoutEvent | None = None


class GoldMarketState(GoldModel):
    instrument: str = "XAUUSD"
    as_of: datetime
    engine_version: str
    available: bool
    quote: NormalizedQuote | None = None
    price_change: Decimal | None = None
    price_change_percent: Decimal | None = None
    structure: MultiTimeframeState | None = None
    spot_state: MarketStructureSnapshot | None = None
    structural_liquidity: StructuralLiquidityContext
    comex_exchange_liquidity: CapabilityState
    breakout: GoldBreakoutContext
    sessions: GoldSessionsSnapshot
    macro: GoldMacroState
    economic_events: EconomicEventCalendar
    event_mode: EventModeState
    freshness: Freshness
    data_quality: DataQuality
    limitations: list[str] = Field(default_factory=list)


class AnalysisSection(GoldModel):
    bias: str
    explanation: str
    facts: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)


class GoldAnalysis(GoldModel):
    instrument: str = "XAUUSD"
    as_of: datetime
    engine_version: str
    generation_mode: GenerationMode
    ai_status: AIStatus
    market_state: str
    summary: str
    evidence_quality: EvidenceQuality
    structure: AnalysisSection
    liquidity: AnalysisSection
    macro: AnalysisSection
    event_risk: str
    action: AnalysisAction
    bull_case: str
    bear_case: str
    range_case: str
    confirmation: list[str]
    invalidation: list[str]
    counter_evidence: list[str]
    risks: list[str]
    data_limitations: list[str]
