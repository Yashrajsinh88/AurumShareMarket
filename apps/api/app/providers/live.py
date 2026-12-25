from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.schemas.common import DataQuality, Freshness


class LiveProviderError(RuntimeError):
    """A provider returned an unusable or unauthenticated live-data response."""


def require_mapping(value: object, *, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise LiveProviderError(f"{context} response has an invalid object shape")
    return value


def require_list(value: object, *, context: str) -> list[Any]:
    if not isinstance(value, list):
        raise LiveProviderError(f"{context} response has an invalid list shape")
    return value


def require_decimal(value: object, *, context: str) -> Decimal:
    try:
        decimal = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LiveProviderError(f"{context} contains an invalid numeric value") from exc
    if not decimal.is_finite() or decimal <= 0:
        raise LiveProviderError(f"{context} contains a non-positive numeric value")
    return decimal


def optional_decimal(value: object, *, context: str) -> Decimal | None:
    if value is None:
        return None
    return require_decimal(value, context=context)


def parse_provider_timestamp(value: object, *, context: str) -> datetime:
    if isinstance(value, bool):
        raise LiveProviderError(f"{context} contains an invalid source timestamp")
    if isinstance(value, (int, float)):
        divisor = 1000 if value > 10_000_000_000 else 1
        try:
            return datetime.fromtimestamp(float(value) / divisor, tz=UTC)
        except (ValueError, OverflowError, OSError) as exc:
            raise LiveProviderError(f"{context} contains an invalid source timestamp") from exc
    if not isinstance(value, str) or not value.strip():
        raise LiveProviderError(f"{context} does not include a source timestamp")
    normalized = value.strip()
    if normalized.isdigit():
        return parse_provider_timestamp(int(normalized), context=context)
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(normalized, "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise LiveProviderError(f"{context} contains an invalid source timestamp") from exc
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def freshness_for(source_timestamp: datetime, *, live_threshold_seconds: int) -> Freshness:
    age_seconds = (datetime.now(UTC) - source_timestamp).total_seconds()
    if age_seconds < -5:
        raise LiveProviderError("Provider timestamp is in the future")
    if age_seconds <= live_threshold_seconds:
        return Freshness.LIVE
    if age_seconds <= live_threshold_seconds * 4:
        return Freshness.DELAYED
    return Freshness.STALE


LIVE_QUALITY = DataQuality.VALID
