from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.engines.gold.schemas import Availability
from app.schemas.common import DataQuality, Freshness, Timeframe


class SetupModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class SetupMarket(StrEnum):
    GOLD = "GOLD"
    INDIA = "INDIA"


class SetupDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class SetupStatus(StrEnum):
    READY = "READY"
    FORMING = "FORMING"
    WAIT = "WAIT"
    INVALIDATED = "INVALIDATED"
    EXPIRED = "EXPIRED"


class SetupType(StrEnum):
    BREAKOUT_CONTINUATION = "BREAKOUT_CONTINUATION"
    BREAKDOWN_CONTINUATION = "BREAKDOWN_CONTINUATION"
    LIQUIDITY_RECLAIM = "LIQUIDITY_RECLAIM"
    TREND_PULLBACK = "TREND_PULLBACK"
    RELATIVE_STRENGTH_WATCH = "RELATIVE_STRENGTH_WATCH"
    STRUCTURE_WATCH = "STRUCTURE_WATCH"


class SetupAction(StrEnum):
    BUY_CANDIDATE = "BUY_CANDIDATE"
    SELL_CANDIDATE = "SELL_CANDIDATE"
    WAIT = "WAIT"
    SETUP_FORMING = "SETUP_FORMING"
    NO_SETUP = "NO_SETUP"


class SetupComponentKey(StrEnum):
    STRUCTURE = "structure"
    VOLUME = "volume"
    LIQUIDITY = "liquidity"
    RELATIVE_STRENGTH = "relative_strength"
    SECTOR = "sector"
    MARKET_BREADTH = "market_breadth"
    NEWS = "news"
    LOCATION_RISK = "location_risk"
    FLOW = "flow"
    MACRO = "macro"
    BREAKOUT_QUALITY = "breakout_quality"
    SESSION_CONTEXT = "session_context"
    NEWS_EVENTS = "news_events"
    LOCATION = "location"


class SetupReferenceLevel(SetupModel):
    label: str
    value: Decimal
    timeframe: Timeframe
    role: str
    source_id: str


class SetupEvidence(SetupModel):
    key: SetupComponentKey
    availability: Availability
    score: int | None = Field(default=None, ge=0, le=100)
    evidence: list[str] = Field(default_factory=list)
    rationale_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_availability(self) -> SetupEvidence:
        if self.availability is Availability.UNAVAILABLE and self.score is not None:
            raise ValueError("unavailable setup evidence cannot have a score")
        if self.availability is Availability.AVAILABLE and self.score is None:
            raise ValueError("available setup evidence requires a score")
        return self


class SetupComponentScore(SetupModel):
    key: SetupComponentKey
    label: str
    weight: int = Field(ge=0, le=100)
    availability: Availability
    raw_score: int | None = Field(default=None, ge=0, le=100)
    weighted_points: Decimal = Field(ge=0, le=100)
    evidence: list[str] = Field(default_factory=list)
    rationale_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class SetupScoringProfile(SetupModel):
    name: str
    market: SetupMarket
    weights: dict[SetupComponentKey, int]
    ready_threshold: int = Field(ge=1, le=100)
    forming_threshold: int = Field(ge=1, le=100)
    minimum_completeness: int = Field(ge=1, le=100)
    horizon_minutes: int = Field(ge=5, le=10_080)

    @model_validator(mode="after")
    def validate_profile(self) -> SetupScoringProfile:
        if sum(self.weights.values()) != 100:
            raise ValueError("setup component weights must sum to 100")
        if self.ready_threshold <= self.forming_threshold:
            raise ValueError("ready threshold must exceed forming threshold")
        return self


class SetupAssessmentInput(SetupModel):
    symbol: str
    display_name: str
    market: SetupMarket
    as_of: datetime
    price: Decimal
    direction: SetupDirection
    setup_type: SetupType
    evidence: dict[SetupComponentKey, SetupEvidence]
    trigger_confirmed: bool = False
    high_event_risk: bool = False
    confirmation: list[str] = Field(default_factory=list)
    invalidation: list[str] = Field(default_factory=list)
    reference_levels: list[SetupReferenceLevel] = Field(default_factory=list)
    counter_evidence: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    freshness: Freshness
    quality: DataQuality
    input_versions: dict[str, str] = Field(default_factory=dict)


class SetupCandidate(SetupModel):
    id: str
    symbol: str
    display_name: str
    market: SetupMarket
    as_of: datetime
    detected_at: datetime
    expires_at: datetime
    engine_version: str
    scoring_profile: str
    setup_type: SetupType
    direction: SetupDirection
    status: SetupStatus
    action_label: SetupAction | None = None
    setup_quality: int = Field(ge=0, le=100)
    evidence_completeness: int = Field(ge=0, le=100)
    rank: int | None = Field(default=None, ge=1)
    price: Decimal
    components: list[SetupComponentScore]
    why: list[str]
    confirmation: list[str]
    invalidation: list[str]
    reference_levels: list[SetupReferenceLevel]
    risks: list[str]
    counter_thesis: str
    counter_evidence: list[str]
    limitations: list[str]
    terminal_reason: str | None = None
    freshness: Freshness
    quality: DataQuality
    input_versions: dict[str, str]


class SetupScanFeed(SetupModel):
    as_of: datetime
    availability: Availability
    engine_version: str
    scope: str
    total: int = Field(ge=0)
    scanned_instruments: int = Field(ge=0)
    candidates: list[SetupCandidate]
    active_filters: dict[str, str | list[str]] = Field(default_factory=dict)
    profiles: list[SetupScoringProfile]
    reason: str | None = None


class SetupScanSummary(SetupModel):
    as_of: datetime
    availability: Availability
    engine_version: str
    scanned_instruments: int = Field(ge=0)
    ready: int = Field(ge=0)
    forming: int = Field(ge=0)
    wait: int = Field(ge=0)
    invalidated: int = Field(ge=0)
    expired: int = Field(ge=0)
    gold_candidates: int = Field(ge=0)
    india_candidates: int = Field(ge=0)
    average_completeness: int = Field(ge=0, le=100)
    reason: str | None = None


class SetupHistory(SetupModel):
    symbol: str
    as_of: datetime
    snapshots: list[SetupCandidate]
