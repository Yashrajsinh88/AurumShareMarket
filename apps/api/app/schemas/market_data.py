from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe


class NormalizedQuote(BaseModel):
    model_config = ConfigDict(frozen=True)

    instrument: str = Field(min_length=1, max_length=64)
    value: Decimal
    source: str = Field(min_length=1, max_length=64)
    source_timestamp: datetime
    received_at: datetime
    latency_ms: int = Field(ge=0)
    freshness: Freshness
    quality: DataQuality
    data_mode: DataMode

    @field_validator("instrument")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("source_timestamp", "received_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value


class NormalizedCandle(BaseModel):
    model_config = ConfigDict(frozen=True)

    instrument: str = Field(min_length=1, max_length=64)
    timeframe: Timeframe
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None
    source: str = Field(min_length=1, max_length=64)
    received_at: datetime
    latency_ms: int = Field(ge=0)
    freshness: Freshness
    quality: DataQuality
    data_mode: DataMode

    @field_validator("instrument")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("timestamp", "received_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_ohlc(self) -> NormalizedCandle:
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError("OHLC values must be positive")
        if self.high < max(self.open, self.close):
            raise ValueError("high must be at least max(open, close)")
        if self.low > min(self.open, self.close):
            raise ValueError("low must be at most min(open, close)")
        if self.high < self.low:
            raise ValueError("high must be greater than or equal to low")
        if self.volume is not None and self.volume < 0:
            raise ValueError("volume cannot be negative")
        return self


class UnavailableCapability(BaseModel):
    instrument: str
    capability: str
    source: str
    as_of: datetime
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    reason: str


class MarketEvent(BaseModel):
    type: str
    instrument: str
    sequence: int = Field(ge=0)
    emitted_at: datetime
    payload: dict[str, Any]
