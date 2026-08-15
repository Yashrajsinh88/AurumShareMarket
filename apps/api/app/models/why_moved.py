from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class WhyMovedSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "why_moved_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id",
            "window",
            "as_of",
            "engine_version",
            name="uq_why_moved_snapshot_observation",
        ),
        Index(
            "ix_why_moved_instrument_window_asof",
            "instrument_id",
            "window",
            "as_of",
        ),
        Index("ix_why_moved_quality_asof", "evidence_quality", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    window: Mapped[str] = mapped_column(String(16), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    availability: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_quality: Mapped[str] = mapped_column(String(16), nullable=False)
    attribution_confidence: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_completeness: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
