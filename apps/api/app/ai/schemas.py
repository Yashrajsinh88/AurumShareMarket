from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.engines.gold.schemas import EvidenceQuality
from app.schemas.common import DataQuality, Freshness


class AIModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class AIIntent(StrEnum):
    MARKET_SUMMARY = "MARKET_SUMMARY"
    WHY_MOVED = "WHY_MOVED"
    STRUCTURE = "STRUCTURE"
    LIQUIDITY = "LIQUIDITY"
    BREAKOUT = "BREAKOUT"
    MARKET_BREADTH = "MARKET_BREADTH"
    SECTOR_STRENGTH = "SECTOR_STRENGTH"
    SETUP_DISCOVERY = "SETUP_DISCOVERY"
    SETUP_EXPLANATION = "SETUP_EXPLANATION"
    DATA_HEALTH = "DATA_HEALTH"


class AIClaimType(StrEnum):
    FACT = "FACT"
    INFERENCE = "INFERENCE"
    SCENARIO = "SCENARIO"
    UNKNOWN = "UNKNOWN"


class AIGenerationMode(StrEnum):
    DETERMINISTIC = "DETERMINISTIC"
    AI_PROVIDER = "AI_PROVIDER"


class AIProviderStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"
    ERROR = "ERROR"


class AISectionKey(StrEnum):
    CURRENT_STATE = "CURRENT_STATE"
    WHAT_HAPPENED = "WHAT_HAPPENED"
    WHY = "WHY"
    STRUCTURE = "STRUCTURE"
    LIQUIDITY = "LIQUIDITY"
    MACRO_CONTEXT = "MACRO_MARKET_CONTEXT"
    NEWS = "NEWS"
    BULL_CASE = "BULL_CASE"
    BEAR_CASE = "BEAR_CASE"
    RANGE_CASE = "RANGE_CASE"
    INVALIDATION = "INVALIDATION"
    WHAT_TO_WATCH = "WHAT_TO_WATCH_NEXT"
    DATA_QUALITY = "DATA_QUALITY"


class AICitation(AIModel):
    id: str
    tool_name: str
    label: str
    source: str
    source_reference: str
    as_of: datetime
    freshness: Freshness
    quality: DataQuality


class AIAnswerSection(AIModel):
    key: AISectionKey
    title: str
    claim_type: AIClaimType
    summary: str
    bullets: list[str] = Field(default_factory=list, max_length=12)
    citation_ids: list[str] = Field(default_factory=list, max_length=12)


class AIToolCall(AIModel):
    name: str
    arguments: dict[str, str | int | bool | None]
    succeeded: bool
    observed_at: datetime
    error: str | None = None


class AIChatRequest(AIModel):
    question: str = Field(min_length=3, max_length=1000)
    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    as_of: datetime | None = None

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("question cannot be empty")
        return normalized

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None


class AIAnalyzeRequest(AIModel):
    symbol: str = Field(min_length=1, max_length=32)
    focus: AIIntent = AIIntent.MARKET_SUMMARY

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()


class AIChatResponse(AIModel):
    analysis_id: str
    question: str
    intent: AIIntent
    scope: str
    instrument: str | None
    as_of: datetime
    engine_version: str
    generation_mode: AIGenerationMode
    provider_status: AIProviderStatus
    provider: str | None = None
    model: str | None = None
    market_state: str
    action: str
    evidence_quality: EvidenceQuality
    summary: str
    sections: list[AIAnswerSection]
    bull_case: str | None = None
    bear_case: str | None = None
    range_case: str | None = None
    confirmation: list[str] = Field(default_factory=list)
    invalidation: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    what_to_watch: list[str] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)
    citations: list[AICitation]
    tool_calls: list[AIToolCall]
    disclaimer: str


class AIProviderSynthesis(AIModel):
    market_state: str
    action: str
    evidence_quality: EvidenceQuality
    summary: str = Field(min_length=1, max_length=4000)
    sections: list[AIAnswerSection] = Field(max_length=16)
    bull_case: str | None = Field(default=None, max_length=2000)
    bear_case: str | None = Field(default=None, max_length=2000)
    range_case: str | None = Field(default=None, max_length=2000)
    confirmation: list[str] = Field(default_factory=list, max_length=20)
    invalidation: list[str] = Field(default_factory=list, max_length=20)
    risks: list[str] = Field(default_factory=list, max_length=20)
    what_to_watch: list[str] = Field(default_factory=list, max_length=20)
    data_limitations: list[str] = Field(default_factory=list, max_length=30)


class AICapabilities(AIModel):
    as_of: datetime
    engine_version: str
    provider_status: AIProviderStatus
    provider: str | None = None
    model: str | None = None
    generation_mode: AIGenerationMode
    tools: list[str]
    suggested_questions: list[str]
    limitations: list[str]


class AIHistoryItem(AIModel):
    analysis_id: str
    requested_at: datetime
    completed_at: datetime | None
    question: str
    intent: AIIntent
    instrument: str | None
    status: str
    generation_mode: AIGenerationMode
    provider_status: AIProviderStatus
    summary: str | None = None


class AIHistory(AIModel):
    as_of: datetime
    items: list[AIHistoryItem]


class AIToolResult(AIModel):
    name: str
    arguments: dict[str, str | int | bool | None]
    succeeded: bool
    observed_at: datetime
    output: dict[str, Any]
    citations: list[AICitation] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    error: str | None = None
