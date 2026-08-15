from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ComponentHealth(BaseModel):
    name: str
    status: Literal["OPERATIONAL", "DEGRADED", "UNAVAILABLE"]
    required: bool
    latency_ms: float | None = None
    detail: str | None = None


class RuntimeHealth(BaseModel):
    status: Literal["READY", "DEGRADED", "NOT_READY"]
    version: str
    data_mode: str
    uptime_seconds: float
    rate_limit_backend: Literal["redis", "local"]
    websocket_connections: int
    market_stream_running: bool
    stream_reconnect_count: int
    active_provider: str
    provider_failover_count: int
    components: list[ComponentHealth]


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    actor_user_id: UUID | None
    action: str
    outcome: str
    resource_type: str
    resource_id: str | None
    ip_address: str | None
    request_id: str | None
    payload: dict[str, Any]


class AuditLogPage(BaseModel):
    as_of: datetime
    total: int
    offset: int
    limit: int
    next_offset: int | None
    items: list[AuditLogRead]
