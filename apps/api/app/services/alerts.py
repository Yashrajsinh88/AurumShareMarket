from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import delete, desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.alerts import AlertEventRecord
from app.schemas.alerts import (
    AlertEvent,
    AlertEventFeed,
    AlertEventSummary,
    AlertSeverity,
    AlertSourceType,
    AlertStatus,
)
from app.schemas.common import DataQuality, Freshness
from app.services.audit import add_audit_log
from app.websocket.hub import WebSocketHub

logger = structlog.get_logger(__name__)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class AlertTransitionConflict(ValueError):
    pass


class AlertCenterService:
    """Durable operator alerts. Source writers stage alerts in their own transaction."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        hub: WebSocketHub | None = None,
        page_limit: int = 100,
    ) -> None:
        self._session_factory = session_factory
        self._hub = hub
        self._page_limit = max(1, min(page_limit, 500))

    @staticmethod
    def _to_event(record: AlertEventRecord) -> AlertEvent:
        return AlertEvent(
            id=str(record.id),
            source_type=AlertSourceType(record.source_type),
            reference_id=str(record.reference_id) if record.reference_id else None,
            instrument=record.instrument,
            alert_type=record.alert_type,
            severity=AlertSeverity(record.severity),
            title=record.title,
            message=record.message,
            triggered_at=_utc(record.triggered_at),
            status=AlertStatus(record.status),
            freshness=Freshness(record.payload.get("freshness", "UNAVAILABLE")),
            quality=DataQuality(record.payload.get("quality", "UNAVAILABLE")),
            payload=record.payload,
        )

    async def stage_alert(
        self,
        session: AsyncSession,
        source_type: AlertSourceType,
        *,
        reference_id: UUID | None,
        alert_type: str,
        severity: AlertSeverity,
        instrument: str | None,
        title: str,
        message: str,
        payload: dict[str, object] | None = None,
        triggered_at: datetime | None = None,
        occurrence: str | None = None,
    ) -> tuple[AlertEvent, bool]:
        """Insert atomically without committing or publishing the caller's transaction.

        An occurrence distinguishes repeated setup transitions on a reused candidate.
        Null references/instruments are included in the unique, non-null identity.
        """
        normalized = (instrument or "").strip().upper() or None
        identity = [
            source_type.value,
            str(reference_id) if reference_id else None,
            alert_type,
            normalized,
            occurrence,
        ]
        dedup_key = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
        dialect = session.get_bind().dialect.name
        if dialect not in {"postgresql", "sqlite"}:
            raise RuntimeError("Alert persistence requires PostgreSQL or SQLite")
        insert = pg_insert if dialect == "postgresql" else sqlite_insert
        statement = (
            insert(AlertEventRecord)
            .values(
                dedup_key=dedup_key,
                source_type=source_type.value,
                reference_id=reference_id,
                instrument=normalized,
                alert_type=alert_type,
                severity=severity.value,
                title=title[:300],
                message=message[:1000],
                triggered_at=_utc(triggered_at or datetime.now(UTC)),
                status=AlertStatus.ACTIVE.value,
                payload=payload or {},
            )
            .on_conflict_do_nothing(index_elements=["dedup_key"])
            .returning(AlertEventRecord.id)
        )
        inserted_id = await session.scalar(statement)
        record = await session.scalar(
            select(AlertEventRecord).where(
                AlertEventRecord.dedup_key == dedup_key,
            )
        )
        assert record is not None
        return self._to_event(record), inserted_id is not None

    async def raise_alert(
        self,
        source_type: AlertSourceType,
        *,
        reference_id: UUID | None,
        alert_type: str,
        severity: AlertSeverity,
        instrument: str | None,
        title: str,
        message: str,
        payload: dict[str, object] | None = None,
        triggered_at: datetime | None = None,
        occurrence: str | None = None,
    ) -> AlertEvent:
        async with self._session_factory() as session:
            event, created = await self.stage_alert(
                session,
                source_type,
                reference_id=reference_id,
                alert_type=alert_type,
                severity=severity,
                instrument=instrument,
                title=title,
                message=message,
                payload=payload,
                triggered_at=triggered_at,
                occurrence=occurrence,
            )
            await session.commit()
        if created:
            await self.publish_events([event])
        return event

    async def publish_events(self, events: list[AlertEvent]) -> None:
        """Best-effort push after commit; polling recovers transport interruptions."""
        if self._hub is None:
            return
        for event in events:
            try:
                await self._hub.publish(
                    "alert.event", event.instrument or "SYSTEM", event.model_dump(mode="json")
                )
            except Exception as exc:
                await logger.awarning(
                    "alert_push_failed", alert_id=event.id, error_type=type(exc).__name__
                )

    async def feed(
        self,
        *,
        source_type: AlertSourceType | None = None,
        status: AlertStatus | None = None,
        instrument: str | None = None,
        severity: AlertSeverity | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> AlertEventFeed:
        page_limit = min(max(limit if limit is not None else self._page_limit, 1), self._page_limit)
        offset = max(0, offset)
        statement = select(AlertEventRecord)
        active_filters: dict[str, str | list[str]] = {}
        for name, value, column in (
            ("source_type", source_type, AlertEventRecord.source_type),
            ("status", status, AlertEventRecord.status),
            ("severity", severity, AlertEventRecord.severity),
        ):
            if value is not None:
                statement = statement.where(column == value.value)
                active_filters[name] = value.value
        normalized = (instrument or "").strip().upper()
        if normalized:
            statement = statement.where(AlertEventRecord.instrument == normalized)
            active_filters["instrument"] = normalized
        async with self._session_factory() as session:
            total = int(
                await session.scalar(select(func.count()).select_from(statement.subquery())) or 0
            )
            records = list(
                (
                    await session.scalars(
                        statement.order_by(
                            desc(AlertEventRecord.triggered_at),
                            desc(AlertEventRecord.id),
                        )
                        .offset(offset)
                        .limit(page_limit)
                    )
                ).all()
            )
        return AlertEventFeed(
            as_of=datetime.now(UTC),
            total=total,
            limit=page_limit,
            offset=offset,
            active_filters=active_filters,
            alerts=[self._to_event(record) for record in records],
        )

    async def summary(self) -> AlertEventSummary:
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(
                        AlertEventRecord.status,
                        AlertEventRecord.source_type,
                        AlertEventRecord.severity,
                        func.count(),
                        func.max(AlertEventRecord.triggered_at),
                    ).group_by(
                        AlertEventRecord.status,
                        AlertEventRecord.source_type,
                        AlertEventRecord.severity,
                    )
                )
            ).all()
        statuses: dict[str, int] = {}
        sources: dict[str, int] = {}
        severities: dict[str, int] = {}
        recent: datetime | None = None
        for status, source, severity, count, latest in rows:
            statuses[status] = statuses.get(status, 0) + count
            sources[source] = sources.get(source, 0) + count
            severities[severity] = severities.get(severity, 0) + count
            latest = _utc(latest)
            recent = max(recent, latest) if recent else latest
        return AlertEventSummary(
            as_of=datetime.now(UTC),
            total=sum(statuses.values()),
            active=statuses.get(AlertStatus.ACTIVE, 0),
            acknowledged=statuses.get(AlertStatus.ACKNOWLEDGED, 0),
            dismissed=statuses.get(AlertStatus.DISMISSED, 0),
            by_source_type=sources,
            by_severity=severities,
            most_recent_at=recent,
        )

    async def _transition(
        self,
        alert_id: UUID,
        new_status: AlertStatus,
        action: str,
        *,
        actor_user_id: UUID | None,
        request_id: str | None,
        ip_address: str | None,
    ) -> AlertEvent:
        async with self._session_factory() as session:
            record = await session.scalar(
                select(AlertEventRecord)
                .where(
                    AlertEventRecord.id == alert_id,
                )
                .with_for_update()
            )
            if record is None:
                raise KeyError(alert_id)
            if record.status == new_status.value:
                return self._to_event(record)
            if record.status == AlertStatus.DISMISSED:
                raise AlertTransitionConflict("A dismissed alert cannot be acknowledged.")
            previous_status = record.status
            record.status = new_status.value
            add_audit_log(
                session,
                action=action,
                resource_type="alert_event",
                resource_id=str(alert_id),
                actor_user_id=actor_user_id,
                request_id=request_id,
                ip_address=ip_address,
                payload={
                    "alert_type": record.alert_type,
                    "source_type": record.source_type,
                    "instrument": record.instrument,
                    "previous_status": previous_status,
                    "new_status": new_status.value,
                },
            )
            await session.commit()
            await session.refresh(record)
            event = self._to_event(record)
        await self.publish_events([event])
        return event

    async def acknowledge(
        self,
        alert_id: UUID,
        *,
        actor_user_id: UUID | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> AlertEvent:
        return await self._transition(
            alert_id,
            AlertStatus.ACKNOWLEDGED,
            "alerts.acknowledge",
            actor_user_id=actor_user_id,
            request_id=request_id,
            ip_address=ip_address,
        )

    async def dismiss(
        self,
        alert_id: UUID,
        *,
        actor_user_id: UUID | None = None,
        request_id: str | None = None,
        ip_address: str | None = None,
    ) -> AlertEvent:
        return await self._transition(
            alert_id,
            AlertStatus.DISMISSED,
            "alerts.dismiss",
            actor_user_id=actor_user_id,
            request_id=request_id,
            ip_address=ip_address,
        )

    async def prune_dismissed(self, retention_days: int) -> int:
        """Retain active/acknowledged work; age dismissed rows by operator action time."""
        cutoff = datetime.now(UTC) - timedelta(days=max(1, retention_days))
        async with self._session_factory() as session:
            removed = list(
                (
                    await session.scalars(
                        delete(AlertEventRecord)
                        .where(
                            AlertEventRecord.status == AlertStatus.DISMISSED,
                            AlertEventRecord.updated_at < cutoff,
                        )
                        .returning(AlertEventRecord.id)
                    )
                ).all()
            )
            await session.commit()
        return len(removed)
