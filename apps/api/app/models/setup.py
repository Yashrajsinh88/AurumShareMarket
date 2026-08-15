from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class SetupCandidateRecord(TimestampMixin, Base):
    __tablename__ = "setup_candidates"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id", "engine_version", name="uq_setup_candidate_instrument_version"
        ),
        Index("ix_setup_candidate_status_quality", "status", "quality_score"),
        Index("ix_setup_candidate_market_asof", "market", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    market: Mapped[str] = mapped_column(String(16), nullable=False)
    setup_type: Mapped[str] = mapped_column(String(48), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    quality_score: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_completeness: Mapped[int] = mapped_column(Integer, nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    scoring_profile: Mapped[str] = mapped_column(String(40), nullable=False)
    current_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class SetupSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "setup_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "candidate_id", "as_of", "engine_version", name="uq_setup_snapshot_observation"
        ),
        Index("ix_setup_snapshot_instrument_asof", "instrument_id", "as_of"),
        Index("ix_setup_snapshot_status_quality", "status", "quality_score"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("setup_candidates.id", ondelete="CASCADE"), nullable=False
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    quality_score: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_completeness: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
