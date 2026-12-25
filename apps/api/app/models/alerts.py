from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class AlertEventRecord(TimestampMixin, Base):
    """Unified, source-agnostic alert event surfaced by the alert center.

    ``reference_id`` is a polymorphic pointer to the originating record (a news
    article id or a setup candidate id) and carries no foreign-key constraint so
    it can reference either table. It is nullable for synthetic/system alerts.
    """

    __tablename__ = "alert_events"
    __table_args__ = (
        UniqueConstraint(
            "dedup_key",
            name="uq_alert_event_dedup",
        ),
        Index("ix_alert_event_status_triggered", "source_type", "status", "triggered_at"),
        Index("ix_alert_event_instrument_triggered", "instrument", "triggered_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column()
    instrument: Mapped[str | None] = mapped_column(String(64))
    alert_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str] = mapped_column(String(1000), nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
