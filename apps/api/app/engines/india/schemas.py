from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.engines.gold.schemas import Availability
from app.engines.market_structure.schemas import MultiTimeframeState, RegimeType
from app.schemas.common import DataQuality, Freshness


class IndiaModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class BreadthLabel(StrEnum):
    STRONG = "STRONG"
    POSITIVE = "POSITIVE"
    MIXED = "MIXED"
    WEAK = "WEAK"
    VERY_WEAK = "VERY_WEAK"
    INSUFFICIENT_COVERAGE = "INSUFFICIENT_COVERAGE"


class RelativeStrengthLabel(StrEnum):
    STRONG = "STRONG"
    NEUTRAL = "NEUTRAL"
    WEAK = "WEAK"
    UNAVAILABLE = "UNAVAILABLE"


class CorporateMateriality(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"


class IndiaCapabilityState(IndiaModel):
    capability: str
    availability: Availability
    as_of: datetime
    source: str | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class ConstituentObservation(IndiaModel):
    symbol: str
    sector: str
    current_price: Decimal
    previous_close: Decimal
    closes: list[Decimal]
    current_volume: Decimal | None = None
    volumes: list[Decimal] = Field(default_factory=list)
    freshness: Freshness
    quality: DataQuality


class SectorSeriesObservation(IndiaModel):
    sector: str
    index_symbol: str
    closes: list[Decimal]
    volumes: list[Decimal] = Field(default_factory=list)
    freshness: Freshness
    quality: DataQuality


class IndiaIndexState(IndiaModel):
    symbol: str
    display_name: str
    as_of: datetime
    available: bool
    price: Decimal | None = None
    change: Decimal | None = None
    change_percent: Decimal | None = None
    structure: MultiTimeframeState | None = None
    regime: RegimeType | None = None
    source: str | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class StockUniverseMember(IndiaModel):
    symbol: str
    company: str
    sector: str
    benchmark_symbol: str
    sector_benchmark_symbol: str | None = None
    breadth_eligible: bool
    available: bool
    price: Decimal | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class StockUniverseState(IndiaModel):
    as_of: datetime
    availability: Availability
    expected_count: int = Field(ge=0)
    available_count: int = Field(ge=0)
    members: list[StockUniverseMember]
    reason: str | None = None


class IndiaBreadthState(IndiaModel):
    as_of: datetime
    engine_version: str
    availability: Availability
    label: BreadthLabel
    universe_size: int = Field(ge=0)
    valid_constituents: int = Field(ge=0)
    coverage_percent: Decimal = Field(ge=0, le=100)
    advancers: int | None = Field(default=None, ge=0)
    decliners: int | None = Field(default=None, ge=0)
    unchanged: int | None = Field(default=None, ge=0)
    advance_decline_ratio: Decimal | None = Field(default=None, ge=0)
    new_highs: int | None = Field(default=None, ge=0)
    new_lows: int | None = Field(default=None, ge=0)
    percent_above_20dma: Decimal | None = Field(default=None, ge=0, le=100)
    percent_above_50dma: Decimal | None = Field(default=None, ge=0, le=100)
    percent_above_200dma: Decimal | None = Field(default=None, ge=0, le=100)
    up_volume: Decimal | None = Field(default=None, ge=0)
    down_volume: Decimal | None = Field(default=None, ge=0)
    volume_scope: str = "LATEST_VALIDATED_BAR"
    missing_metrics: list[str] = Field(default_factory=list)
    freshness: Freshness
    quality: DataQuality
    reason: str | None = None


class SectorStrength(IndiaModel):
    sector: str
    index_symbol: str
    score: int = Field(ge=0, le=100)
    rank: int = Field(ge=1)
    return_1d: Decimal | None = None
    return_5d: Decimal | None = None
    return_20d: Decimal | None = None
    relative_return_5d: Decimal | None = None
    breadth_percent: Decimal | None = Field(default=None, ge=0, le=100)
    volume_ratio: Decimal | None = Field(default=None, ge=0)
    component_scores: dict[str, int]
    missing_components: list[str]
    freshness: Freshness
    quality: DataQuality


class SectorRotationState(IndiaModel):
    as_of: datetime
    engine_version: str
    availability: Availability
    expected_sectors: int = Field(ge=0)
    ranked_sectors: int = Field(ge=0)
    rankings: list[SectorStrength]
    strongest: str | None = None
    weakest: str | None = None
    reason: str | None = None


class RelativeStrengthSnapshot(IndiaModel):
    symbol: str
    company: str
    sector: str
    as_of: datetime
    engine_version: str
    availability: Availability
    score: int | None = Field(default=None, ge=0, le=100)
    versus_market: RelativeStrengthLabel
    versus_sector: RelativeStrengthLabel
    stock_return_1d: Decimal | None = None
    stock_return_5d: Decimal | None = None
    stock_return_20d: Decimal | None = None
    market_relative_5d: Decimal | None = None
    sector_relative_5d: Decimal | None = None
    benchmark_symbol: str
    sector_benchmark_symbol: str | None = None
    missing_components: list[str] = Field(default_factory=list)
    freshness: Freshness
    quality: DataQuality
    reason: str | None = None


class CorporateAnnouncement(IndiaModel):
    id: str
    symbol: str
    company: str
    title: str
    category: str
    published_at: datetime
    source: str
    source_reference: str
    attachment_reference: str | None = None
    materiality: CorporateMateriality
    affected_segments: list[str] = Field(default_factory=list)
    estimated_financial_impact: Decimal | None = None
    freshness: Freshness
    quality: DataQuality
    metadata: dict[str, Any] = Field(default_factory=dict)


class CorporateEventState(IndiaModel):
    as_of: datetime
    availability: Availability
    events: list[CorporateAnnouncement]
    source: str | None = None
    reason: str | None = None


class IndiaIndicesState(IndiaModel):
    as_of: datetime
    nifty: IndiaIndexState
    banknifty: IndiaIndexState


class IndiaMarketState(IndiaModel):
    market: str = "INDIA"
    as_of: datetime
    engine_version: str
    available: bool
    indices: IndiaIndicesState
    universe: StockUniverseState
    breadth: IndiaBreadthState
    sector_rotation: SectorRotationState
    relative_strength: list[RelativeStrengthSnapshot]
    corporate_events: CorporateEventState
    fii_dii: IndiaCapabilityState
    freshness: Freshness
    quality: DataQuality
    limitations: list[str] = Field(default_factory=list)
