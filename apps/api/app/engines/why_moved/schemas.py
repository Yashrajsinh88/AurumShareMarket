from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.engines.gold.schemas import Availability, EvidenceQuality
from app.schemas.common import DataQuality, Freshness, Timeframe


class AttributionModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class AttributionWindow(StrEnum):
    M15 = "15m"
    H1 = "1h"
    TODAY = "TODAY"
    WEEK = "WEEK"


class MoveDirection(StrEnum):
    UP = "UP"
    DOWN = "DOWN"
    FLAT = "FLAT"


class EvidenceDirection(StrEnum):
    SUPPORTS_MOVE = "SUPPORTS_MOVE"
    CONFLICTS_MOVE = "CONFLICTS_MOVE"
    NEUTRAL = "NEUTRAL"


class EvidenceRole(StrEnum):
    DRIVER = "DRIVER"
    SUPPORTING = "SUPPORTING"
    TECHNICAL = "TECHNICAL"
    FLOW = "FLOW"


class EvidenceType(StrEnum):
    NEWS = "NEWS"
    CORPORATE_EVENT = "CORPORATE_EVENT"
    MACRO = "MACRO"
    FUTURES_FLOW = "FUTURES_FLOW"
    INSTITUTIONAL_FLOW = "INSTITUTIONAL_FLOW"
    MARKET_BREADTH = "MARKET_BREADTH"
    SECTOR_ROTATION = "SECTOR_ROTATION"
    RELATIVE_STRENGTH = "RELATIVE_STRENGTH"
    VOLUME = "VOLUME"
    STRUCTURE = "STRUCTURE"
    LIQUIDITY = "LIQUIDITY"
    BREAKOUT = "BREAKOUT"
    REGIME = "REGIME"


class EvidenceCategory(StrEnum):
    PRIMARY_DRIVER = "PRIMARY_DRIVER"
    SUPPORTING_DRIVER = "SUPPORTING_DRIVER"
    TECHNICAL_AMPLIFIER = "TECHNICAL_AMPLIFIER"
    FLOW = "FLOW"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"


class ClaimLanguage(StrEnum):
    MOST_CONSISTENT_WITH = "Most consistent with"
    LIKELY_CONTRIBUTOR = "Likely contributor"
    SUPPORTING_FACTOR = "Supporting factor"
    TECHNICAL_AMPLIFIER = "Technical amplifier"
    CONFLICTING_EVIDENCE = "Conflicting evidence"
    UNCERTAIN = "Uncertain"


class AttributionCapability(AttributionModel):
    capability: str
    availability: Availability
    weight: int = Field(ge=0, le=100)
    source: str | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class AttributionPriceMove(AttributionModel):
    start_at: datetime
    end_at: datetime
    start_price: Decimal
    end_price: Decimal
    absolute_change: Decimal
    percent_change: Decimal
    direction: MoveDirection
    high: Decimal
    low: Decimal
    candle_count: int = Field(ge=1)
    volume_ratio: Decimal | None = Field(default=None, ge=0)
    timeframe: Timeframe
    source: str
    freshness: Freshness
    quality: DataQuality


class AttributionEvidenceCandidate(AttributionModel):
    id: str
    evidence_type: EvidenceType
    role: EvidenceRole
    title: str
    detail: str
    direction: EvidenceDirection
    score: int = Field(ge=0, le=100)
    observed_at: datetime
    source: str
    source_reference: str | None = None
    quality: DataQuality
    values: dict[str, str | int | bool | None] = Field(default_factory=dict)
    rationale_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class RankedAttributionEvidence(AttributionModel):
    id: str
    rank: int = Field(ge=1)
    category: EvidenceCategory
    claim_language: ClaimLanguage
    evidence_type: EvidenceType
    title: str
    detail: str
    direction: EvidenceDirection
    score: int = Field(ge=0, le=100)
    observed_at: datetime
    source: str
    source_reference: str | None = None
    quality: DataQuality
    values: dict[str, str | int | bool | None] = Field(default_factory=dict)
    rationale_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class AttributionTimelineEvent(AttributionModel):
    id: str
    occurred_at: datetime
    event_type: EvidenceType
    title: str
    detail: str
    source: str
    evidence_id: str | None = None
    importance: int = Field(ge=0, le=100)
    quality: DataQuality


class WhyMovedAttribution(AttributionModel):
    symbol: str
    display_name: str
    as_of: datetime
    window: AttributionWindow
    window_start: datetime
    engine_version: str
    availability: Availability
    price_move: AttributionPriceMove
    primary_driver: RankedAttributionEvidence | None = None
    supporting_drivers: list[RankedAttributionEvidence]
    technical_amplifiers: list[RankedAttributionEvidence]
    flow_evidence: list[RankedAttributionEvidence]
    conflicting_evidence: list[RankedAttributionEvidence]
    timeline: list[AttributionTimelineEvent]
    evidence_quality: EvidenceQuality
    attribution_confidence: int = Field(ge=0, le=100)
    evidence_completeness: int = Field(ge=0, le=100)
    summary: str
    disclaimer: str
    capabilities: list[AttributionCapability]
    limitations: list[str]
    input_versions: dict[str, str]

    @model_validator(mode="after")
    def validate_primary_category(self) -> WhyMovedAttribution:
        if (
            self.primary_driver is not None
            and self.primary_driver.category is not EvidenceCategory.PRIMARY_DRIVER
        ):
            raise ValueError("primary driver must use the primary-driver category")
        return self


class WhyMovedInstrument(AttributionModel):
    symbol: str
    display_name: str
    market: str
    asset_class: str
    timezone: str


class WhyMovedInstrumentCatalog(AttributionModel):
    as_of: datetime
    engine_version: str
    instruments: list[WhyMovedInstrument]
