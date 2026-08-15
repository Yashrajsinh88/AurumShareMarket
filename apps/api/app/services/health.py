from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.health import DataSourceHealth


async def record_source_health(
    session: AsyncSession,
    *,
    provider: str,
    capability: str,
    status: str,
    latency_ms: int | None,
    message: str | None = None,
    details: dict[str, Any] | None = None,
    failed: bool = False,
) -> DataSourceHealth:
    statement = select(DataSourceHealth).where(
        DataSourceHealth.provider == provider,
        DataSourceHealth.capability == capability,
    )
    health = await session.scalar(statement)
    if health is None:
        health = DataSourceHealth(provider=provider, capability=capability, status=status)
        session.add(health)
    health.status = status
    health.last_update_at = datetime.now(UTC)
    health.latency_ms = latency_ms
    health.message = message
    health.details = details or {}
    health.consecutive_failures = (health.consecutive_failures or 0) + 1 if failed else 0
    await session.flush()
    return health


async def list_source_health(session: AsyncSession) -> list[DataSourceHealth]:
    return list(
        (
            await session.scalars(
                select(DataSourceHealth).order_by(
                    DataSourceHealth.provider, DataSourceHealth.capability
                )
            )
        ).all()
    )
