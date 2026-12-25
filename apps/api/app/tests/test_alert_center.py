from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.alerts import AlertEventRecord
from app.models.audit import AuditLog
from app.schemas.alerts import AlertSeverity, AlertSourceType, AlertStatus
from app.services.alerts import AlertCenterService


class _RecordingHub:
    """Captures hub.publish calls without needing a live socket."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str, dict[str, object]]] = []

    async def publish(self, event_type: str, instrument: str, payload: dict[str, object]) -> None:
        self.published.append((event_type, instrument, payload))


async def test_raise_alert_creates_row_and_is_idempotent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory)
    reference = uuid4()
    first = await service.raise_alert(
        AlertSourceType.SETUP,
        reference_id=reference,
        alert_type="SETUP_READY",
        severity=AlertSeverity.HIGH,
        instrument="XAUUSD",
        title="Gold setup ready",
        message="Setup reached READY.",
        payload={"candidate_id": "c1"},
    )
    # A second raise with the same dedup key must not create a new row.
    second = await service.raise_alert(
        AlertSourceType.SETUP,
        reference_id=reference,
        alert_type="SETUP_READY",
        severity=AlertSeverity.HIGH,
        instrument="xauusd",  # normalized to the same instrument
        title="Gold setup ready",
        message="Setup reached READY.",
    )
    assert first.id == second.id
    async with session_factory() as session:
        count = await session.scalar(select(func.count()).select_from(AlertEventRecord))
    assert count == 1


async def test_raise_alert_publishes_only_on_new_row(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    hub = _RecordingHub()
    service = AlertCenterService(session_factory, hub=hub)  # type: ignore[arg-type]
    reference = uuid4()
    await service.raise_alert(
        AlertSourceType.NEWS,
        reference_id=reference,
        alert_type="NEWS_IMPACT",
        severity=AlertSeverity.MEDIUM,
        instrument="NIFTY",
        title="High-impact event",
        message="Review evidence.",
    )
    assert len(hub.published) == 1
    assert hub.published[0][0] == "alert.event"
    assert hub.published[0][1] == "NIFTY"
    # Re-raise: idempotent, no new publish.
    await service.raise_alert(
        AlertSourceType.NEWS,
        reference_id=reference,
        alert_type="NEWS_IMPACT",
        severity=AlertSeverity.MEDIUM,
        instrument="NIFTY",
        title="High-impact event",
        message="Review evidence.",
    )
    assert len(hub.published) == 1


async def test_system_target_when_instrument_absent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    hub = _RecordingHub()
    service = AlertCenterService(session_factory, hub=hub)  # type: ignore[arg-type]
    await service.raise_alert(
        AlertSourceType.NEWS,
        reference_id=uuid4(),
        alert_type="NEWS_IMPACT",
        severity=AlertSeverity.HIGH,
        instrument=None,
        title="System-level event",
        message="No instrument bound.",
    )
    assert hub.published[0][1] == "SYSTEM"


async def test_acknowledge_and_dismiss_persist_and_audit(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory)
    created = await service.raise_alert(
        AlertSourceType.SETUP,
        reference_id=uuid4(),
        alert_type="SETUP_INVALIDATED",
        severity=AlertSeverity.MEDIUM,
        instrument="RELIANCE",
        title="Setup invalidated",
        message="Setup was invalidated.",
    )
    acknowledged = await service.acknowledge(UUID(created.id))
    assert acknowledged.status is AlertStatus.ACKNOWLEDGED
    dismissed = await service.dismiss(UUID(created.id))
    assert dismissed.status is AlertStatus.DISMISSED

    async with session_factory() as session:
        audit_rows = list((await session.scalars(select(AuditLog))).all())
    actions = {row.action for row in audit_rows}
    assert "alerts.acknowledge" in actions
    assert "alerts.dismiss" in actions


async def test_unknown_alert_id_raises_key_error(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory)
    with pytest.raises(KeyError):
        await service.acknowledge(uuid4())


async def test_summary_counts(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory)
    for index in range(3):
        await service.raise_alert(
            AlertSourceType.NEWS,
            reference_id=uuid4(),
            alert_type="NEWS_IMPACT",
            severity=AlertSeverity.HIGH,
            instrument="XAUUSD",
            title=f"Event {index}",
            message="Event message.",
        )
    summary = await service.summary()
    assert summary.total == 3
    assert summary.active == 3
    assert summary.by_source_type == {"NEWS": 3}
    assert summary.by_severity == {"HIGH": 3}
    assert summary.most_recent_at is not None


async def test_concurrent_global_alert_retries_create_one_row(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'concurrent.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    hub = _RecordingHub()
    service = AlertCenterService(factory, hub=hub)  # type: ignore[arg-type]
    try:
        events = await asyncio.gather(
            *(
                service.raise_alert(
                    AlertSourceType.NEWS,
                    reference_id=None,
                    instrument=None,
                    alert_type="NEWS_IMPACT",
                    severity=AlertSeverity.HIGH,
                    title="Global event",
                    message="Evidence reviewed.",
                )
                for _ in range(8)
            )
        )
        assert len({event.id for event in events}) == 1
        assert (await service.summary()).total == 1
        assert len(hub.published) == 1
    finally:
        await engine.dispose()


async def test_stage_alert_rolls_back_and_never_pushes_uncommitted_data(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    hub = _RecordingHub()
    service = AlertCenterService(session_factory, hub=hub)  # type: ignore[arg-type]
    async with session_factory() as session:
        _, created = await service.stage_alert(
            session,
            AlertSourceType.SETUP,
            reference_id=uuid4(),
            instrument="XAUUSD",
            alert_type="SETUP_READY",
            severity=AlertSeverity.HIGH,
            title="Ready",
            message="Review evidence.",
        )
        assert created
        await session.rollback()
    assert (await service.summary()).total == 0
    assert not hub.published


async def test_filtering_pagination_and_status_push(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    hub = _RecordingHub()
    service = AlertCenterService(session_factory, hub=hub, page_limit=2)  # type: ignore[arg-type]
    reference = uuid4()
    timestamp = datetime.now(UTC)
    for i in range(4):
        await service.raise_alert(
            AlertSourceType.SETUP,
            reference_id=reference,
            instrument=" xauusd ",
            alert_type="SETUP_READY",
            severity=AlertSeverity.HIGH if i % 2 else AlertSeverity.LOW,
            title="Ready",
            message="Review evidence.",
            occurrence=str(i),
            triggered_at=timestamp + timedelta(minutes=i),
        )
    assert (await service.summary()).total == 4  # distinct transition occurrences
    first = await service.feed(limit=500)
    second = await service.feed(offset=2)
    assert len(first.alerts) == len(second.alerts) == 2
    assert first.alerts[0].triggered_at > second.alerts[0].triggered_at
    assert not {a.id for a in first.alerts}.intersection(a.id for a in second.alerts)
    filtered = await service.feed(severity=AlertSeverity.HIGH, instrument="xauusd")
    assert filtered.total == 2
    assert all(a.severity is AlertSeverity.HIGH for a in filtered.alerts)
    await service.acknowledge(UUID(first.alerts[0].id))
    assert len(hub.published) == 5
    assert hub.published[-1][2]["status"] == "ACKNOWLEDGED"
    await service.acknowledge(UUID(first.alerts[0].id))
    assert len(hub.published) == 5


async def test_retention_preserves_active_and_recently_reviewed_historical_alerts(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = AlertCenterService(session_factory)
    ids = []
    for _ in range(3):
        event = await service.raise_alert(
            AlertSourceType.NEWS,
            reference_id=uuid4(),
            instrument=None,
            alert_type="NEWS_IMPACT",
            severity=AlertSeverity.HIGH,
            title="Historical news",
            message="Historical evidence.",
            triggered_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        ids.append(UUID(event.id))
    await service.dismiss(ids[0])
    await service.dismiss(ids[1])
    async with session_factory() as session:
        old = await session.get(AlertEventRecord, ids[0])
        assert old is not None
        old.updated_at = datetime.now(UTC) - timedelta(days=31)
        await session.commit()
    assert await service.prune_dismissed(30) == 1
    assert (await service.summary()).total == 2
    assert (await service.summary()).active == 1


async def test_push_failure_keeps_durable_alert(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = _RecordingHub()

    async def fail(*args: object) -> None:
        raise ConnectionError("Disconnected")

    monkeypatch.setattr(hub, "publish", fail)
    service = AlertCenterService(session_factory, hub=hub)  # type: ignore[arg-type]
    await service.raise_alert(
        AlertSourceType.NEWS,
        reference_id=uuid4(),
        instrument=None,
        alert_type="NEWS_IMPACT",
        severity=AlertSeverity.HIGH,
        title="News",
        message="Evidence",
    )
    assert (await service.summary()).total == 1
