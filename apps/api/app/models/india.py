from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class CorporateAnnouncementRecord(TimestampMixin, Base):
    __tablename__ = "corporate_announcements"
    __table_args__ = (
        UniqueConstraint(
            "provider_announcement_id",
            "source",
            name="uq_corporate_announcement_provider",
        ),
        Index("ix_corporate_announcement_symbol_time", "symbol", "published_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    provider_announcement_id: Mapped[str] = mapped_column(String(160), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    company: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(512), nullable=False)
    attachment_reference: Mapped[str | None] = mapped_column(String(512))
    materiality: Mapped[str] = mapped_column(String(16), nullable=False)
    affected_segments: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    estimated_financial_impact: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    freshness: Mapped[str] = mapped_column(String(16), nullable=False)
    quality: Mapped[str] = mapped_column(String(16), nullable=False)
    announcement_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class IndiaMarketStateRecord(TimestampMixin, Base):
    __tablename__ = "india_market_states"
    __table_args__ = (
        UniqueConstraint("market", "engine_version", name="uq_india_market_state_version"),
        Index("ix_india_market_state_asof", "market", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    market: Mapped[str] = mapped_column(String(24), nullable=False, default="INDIA")
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    freshness: Mapped[str] = mapped_column(String(16), nullable=False)
    data_quality: Mapped[str] = mapped_column(String(16), nullable=False)
    state_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class IndiaBreadthSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "india_breadth_snapshots"
    __table_args__ = (
        UniqueConstraint("universe", "engine_version", name="uq_india_breadth_version"),
        Index("ix_india_breadth_asof", "universe", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    universe: Mapped[str] = mapped_column(String(64), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    coverage_percent: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class SectorRotationSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "sector_rotation_snapshots"
    __table_args__ = (
        UniqueConstraint("market", "engine_version", name="uq_sector_rotation_version"),
        Index("ix_sector_rotation_asof", "market", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    market: Mapped[str] = mapped_column(String(24), nullable=False, default="INDIA")
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class RelativeStrengthSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "relative_strength_snapshots"
    __table_args__ = (
        UniqueConstraint("instrument_id", "engine_version", name="uq_relative_strength_version"),
        Index("ix_relative_strength_asof", "instrument_id", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    score: Mapped[int | None] = mapped_column()
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
