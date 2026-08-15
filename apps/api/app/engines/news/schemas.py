from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.engines.gold.schemas import Availability, EvidenceQuality
from app.schemas.common import DataQuality, Freshness


class NewsModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class NewsSourceTier(StrEnum):
    OFFICIAL = "OFFICIAL"
    LICENSED = "LICENSED"
    SUPPLEMENTAL = "SUPPLEMENTAL"


class NewsCategory(StrEnum):
    MACRO = "MACRO"
    MONETARY_POLICY = "MONETARY_POLICY"
    INFLATION = "INFLATION"
    LABOR = "LABOR"
    GEOPOLITICS = "GEOPOLITICS"
    EARNINGS = "EARNINGS"
    GUIDANCE = "GUIDANCE"
    ORDER_WIN = "ORDER_WIN"
    CONTRACT_LOSS = "CONTRACT_LOSS"
    MERGERS_ACQUISITIONS = "M&A"
    CAPEX = "CAPEX"
    MANAGEMENT_CHANGE = "MANAGEMENT_CHANGE"
    DIVIDEND = "DIVIDEND"
    BUYBACK = "BUYBACK"
    STOCK_SPLIT = "STOCK_SPLIT"
    FUND_RAISE = "FUND_RAISE"
    DEBT = "DEBT"
    CREDIT_RATING = "CREDIT_RATING"
    REGULATORY_ACTION = "REGULATORY_ACTION"
    LEGAL = "LEGAL"
    PRODUCT = "PRODUCT"
    SECTOR = "SECTOR"
    OTHER = "OTHER"


class NewsSentiment(StrEnum):
    POSITIVE = "POSITIVE"
    NEGATIVE = "NEGATIVE"
    MIXED = "MIXED"
    NEUTRAL = "NEUTRAL"


class NewsMateriality(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNKNOWN = "UNKNOWN"


class NewsEntityType(StrEnum):
    INSTRUMENT = "INSTRUMENT"
    COMPANY = "COMPANY"
    SECTOR = "SECTOR"
    INSTITUTION = "INSTITUTION"
    TOPIC = "TOPIC"


class NewsLinkType(StrEnum):
    INSTRUMENT = "INSTRUMENT"
    SECTOR = "SECTOR"
    MARKET = "MARKET"


class NewsMappingMethod(StrEnum):
    EXPLICIT_SYMBOL = "EXPLICIT_SYMBOL"
    COMPANY_NAME = "COMPANY_NAME"
    EXACT_KEYWORD = "EXACT_KEYWORD"


class NewsAlertSeverity(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class NewsAlertStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DISMISSED = "DISMISSED"


class RawNewsArticle(NewsModel):
    provider_article_id: str = Field(min_length=1, max_length=160)
    source: str = Field(min_length=1, max_length=80)
    source_tier: NewsSourceTier
    source_reference: str = Field(min_length=1, max_length=1024)
    title: str = Field(min_length=3, max_length=500)
    summary: str | None = Field(default=None, max_length=2000)
    content_text: str | None = Field(default=None, max_length=100_000)
    published_at: datetime
    received_at: datetime
    language: str = Field(default="en", min_length=2, max_length=16)
    freshness: Freshness
    quality: DataQuality

    @field_validator("published_at", "received_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("news timestamps must include a timezone")
        return value

    @field_validator("title", "summary", "content_text")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @field_validator("source_reference")
    @classmethod
    def validate_source_reference(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned.casefold().startswith(("javascript:", "data:", "file:", "vbscript:")):
            raise ValueError("source_reference uses a prohibited URI scheme")
        if any(ord(character) < 32 for character in cleaned):
            raise ValueError("source_reference cannot contain control characters")
        return cleaned

    @model_validator(mode="after")
    def validate_observation_times(self) -> RawNewsArticle:
        if self.published_at > self.received_at:
            raise ValueError("published_at cannot be later than received_at")
        return self


class RegistryNewsEntity(NewsModel):
    symbol: str
    company: str
    market: str
    asset_class: str
    sector: str | None = None


class ExtractedNewsEntity(NewsModel):
    entity_type: NewsEntityType
    value: str
    normalized_value: str
    extraction_method: NewsMappingMethod
    confidence: int = Field(ge=0, le=100)


class NewsAssetLink(NewsModel):
    link_type: NewsLinkType
    value: str
    mapping_method: NewsMappingMethod
    confidence: int = Field(ge=0, le=100)


class NewsClassification(NewsModel):
    category: NewsCategory
    sentiment: NewsSentiment
    materiality: NewsMateriality
    evidence_quality: EvidenceQuality
    importance: int = Field(ge=0, le=100)
    rationale_codes: list[str] = Field(default_factory=list)


class NewsMarketReaction(NewsModel):
    symbol: str
    availability: Availability
    as_of: datetime
    window_minutes: int = Field(ge=1)
    baseline_at: datetime | None = None
    observed_at: datetime | None = None
    price_change_percent: Decimal | None = None
    volume_ratio: Decimal | None = Field(default=None, ge=0)
    confirmed: bool = False
    reason: str | None = None


class NewsArticle(NewsModel):
    id: str
    provider_article_id: str
    source: str
    source_tier: NewsSourceTier
    source_reference: str
    title: str
    summary: str | None
    published_at: datetime
    received_at: datetime
    language: str
    category: NewsCategory
    sentiment: NewsSentiment
    materiality: NewsMateriality
    evidence_quality: EvidenceQuality
    original_importance: int = Field(ge=0, le=100)
    current_importance: int = Field(ge=0, le=100)
    entities: list[ExtractedNewsEntity]
    affected_assets: list[str]
    affected_sectors: list[str]
    reactions: list[NewsMarketReaction]
    market_reaction_confirmed: bool
    engine_version: str
    freshness: Freshness
    quality: DataQuality
    expires_at: datetime


class NewsProviderCapability(NewsModel):
    capability: str = "NEWS_INGESTION"
    availability: Availability
    as_of: datetime
    provider: str | None = None
    source_tier: NewsSourceTier | None = None
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str | None = None


class NewsFeed(NewsModel):
    as_of: datetime
    availability: Availability
    total: int = Field(ge=0)
    articles: list[NewsArticle]
    capability: NewsProviderCapability
    active_filters: dict[str, str | list[str]] = Field(default_factory=dict)
    reason: str | None = None


class NewsImpactAlert(NewsModel):
    id: str
    article_id: str
    alert_type: str
    severity: NewsAlertSeverity
    instrument: str | None = None
    title: str
    message: str
    triggered_at: datetime
    status: NewsAlertStatus
    payload: dict[str, Any] = Field(default_factory=dict)


class NewsAlertFeed(NewsModel):
    as_of: datetime
    alerts: list[NewsImpactAlert]


class NewsIngestionResult(NewsModel):
    article_id: str
    created: bool
    duplicate_reason: str | None = None
    alert_ids: list[str] = Field(default_factory=list)
