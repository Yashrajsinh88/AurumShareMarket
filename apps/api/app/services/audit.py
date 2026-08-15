from __future__ import annotations

import hashlib
import re
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog

_SENSITIVE_KEY = re.compile(
    r"password|token|secret|api[_-]?key|authorization|cookie|credential", re.IGNORECASE
)


class AuditOutcome(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILURE = "FAILURE"


def identity_fingerprint(value: str) -> str:
    normalized = value.strip().casefold().encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()[:24]


def sanitized_audit_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    sanitized = _sanitize(payload or {}, depth=0)
    return sanitized if isinstance(sanitized, dict) else {}


def _sanitize(value: Any, *, depth: int) -> Any:
    if depth >= 4:
        return "[TRUNCATED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:512]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for raw_key, item in list(value.items())[:50]:
            key = str(raw_key)[:64]
            if _SENSITIVE_KEY.search(key):
                cleaned[key] = "[REDACTED]"
            else:
                cleaned[key] = _sanitize(item, depth=depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_sanitize(item, depth=depth + 1) for item in value[:50]]
    return str(value)[:512]


def add_audit_log(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    actor_user_id: UUID | None = None,
    resource_id: str | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    payload: dict[str, Any] | None = None,
) -> AuditLog:
    record = AuditLog(
        actor_user_id=actor_user_id,
        action=action[:96],
        resource_type=resource_type[:64],
        resource_id=resource_id[:128] if resource_id else None,
        ip_address=ip_address[:64] if ip_address else None,
        request_id=request_id[:128] if request_id else None,
        outcome=outcome.value,
        payload=sanitized_audit_payload(payload),
    )
    session.add(record)
    return record
