from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataQuality, Freshness


class AlertModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class AlertSourceType(StrEnum):
    NEWS = "NEWS"
    SETUP = "SETUP"


class AlertStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    DISMISSED = "DISMISSED"


class AlertSeverity(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class AlertEvent(AlertModel):
    id: str
    source_type: AlertSourceType
    reference_id: str | None = None
    instrument: str | None = None
    alert_type: str
    severity: AlertSeverity
    title: str
    message: str
    triggered_at: datetime
    status: AlertStatus
    freshness: Freshness = Freshness.UNAVAILABLE
    quality: DataQuality = DataQuality.UNAVAILABLE
    payload: dict[str, Any] = Field(default_factory=dict)


class AlertEventFeed(AlertModel):
    as_of: datetime
    total: int = Field(ge=0)
    active_filters: dict[str, str | list[str]] = Field(default_factory=dict)
    alerts: list[AlertEvent]
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
    reason: str | None = None


class AlertEventSummary(AlertModel):
    as_of: datetime
    total: int = Field(ge=0)
    active: int = Field(ge=0)
    acknowledged: int = Field(ge=0)
    dismissed: int = Field(ge=0)
    by_source_type: dict[str, int] = Field(default_factory=dict)
    by_severity: dict[str, int] = Field(default_factory=dict)
    most_recent_at: datetime | None = None
