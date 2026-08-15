from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.operations import RuntimeHealth


class DataSourceHealthRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    capability: str
    status: str
    last_update_at: datetime | None
    latency_ms: int | None
    consecutive_failures: int
    message: str | None
    details: dict[str, Any]

    @field_validator("last_update_at")
    @classmethod
    def normalize_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class SystemHealthResponse(BaseModel):
    status: str
    data_mode: str
    websocket_connections: int
    sources: list[DataSourceHealthRead]
    runtime: RuntimeHealth
