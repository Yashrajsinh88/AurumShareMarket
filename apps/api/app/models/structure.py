from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class SwingPointRecord(TimestampMixin, Base):
    __tablename__ = "swing_points"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id", "timeframe", "engine_event_id", name="uq_swing_engine_event"
        ),
        Index(
            "ix_swing_instrument_timeframe_confirmed", "instrument_id", "timeframe", "confirmed_at"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    engine_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    swing_type: Mapped[str] = mapped_column(String(24), nullable=False)
    structure_class: Mapped[str] = mapped_column(String(16), nullable=False)
    swing_label: Mapped[str] = mapped_column(String(16), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    pivot_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    strength: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class MarketStructureStateRecord(TimestampMixin, Base):
    __tablename__ = "market_structure_states"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id", "timeframe", "engine_version", name="uq_structure_state_version"
        ),
        Index("ix_structure_state_instrument_timeframe", "instrument_id", "timeframe"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    external_structure: Mapped[str] = mapped_column(String(32), nullable=False)
    internal_structure: Mapped[str] = mapped_column(String(32), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    freshness: Mapped[str] = mapped_column(String(16), nullable=False)
    data_quality: Mapped[str] = mapped_column(String(16), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    state_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class StructureEventRecord(TimestampMixin, Base):
    __tablename__ = "structure_events"
    __table_args__ = (
        UniqueConstraint("engine_event_id", name="uq_structure_event_engine_id"),
        Index(
            "ix_structure_event_instrument_timeframe_time",
            "instrument_id",
            "timeframe",
            "confirmed_at",
        ),
        Index("ix_structure_event_type_time", "event_type", "confirmed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    engine_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    structure_class: Mapped[str] = mapped_column(String(16), nullable=False)
    level: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quality: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class LiquidityLevelRecord(TimestampMixin, Base):
    __tablename__ = "liquidity_levels"
    __table_args__ = (
        UniqueConstraint("engine_event_id", name="uq_liquidity_level_engine_id"),
        Index("ix_liquidity_level_instrument_status", "instrument_id", "timeframe", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    engine_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    lower_bound: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    upper_bound: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    reference_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    strength: Mapped[int] = mapped_column(Integer, nullable=False)
    touch_count: Mapped[int] = mapped_column(Integer, nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class LiquidityEventRecord(TimestampMixin, Base):
    __tablename__ = "liquidity_events"
    __table_args__ = (
        UniqueConstraint("engine_event_id", name="uq_liquidity_event_engine_id"),
        Index("ix_liquidity_event_instrument_time", "instrument_id", "timeframe", "confirmed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    engine_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    level_id: Mapped[str] = mapped_column(String(36), nullable=False)
    level: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    extreme: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    strength: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class BreakoutEventRecord(TimestampMixin, Base):
    __tablename__ = "breakout_events"
    __table_args__ = (
        UniqueConstraint("engine_event_id", name="uq_breakout_event_engine_id"),
        Index("ix_breakout_event_instrument_time", "instrument_id", "timeframe", "confirmed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    engine_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    level_id: Mapped[str] = mapped_column(String(36), nullable=False)
    level: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quality: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )


class MarketRegimeRecord(TimestampMixin, Base):
    __tablename__ = "market_regimes"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id", "timeframe", "as_of", "engine_version", name="uq_regime_observation"
        ),
        Index("ix_regime_instrument_timeframe_asof", "instrument_id", "timeframe", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    regime: Mapped[str] = mapped_column(String(32), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    atr_percentile: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    directional_efficiency: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)


class MarketStateSnapshotRecord(TimestampMixin, Base):
    __tablename__ = "market_state_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id", "timeframe", "as_of", "engine_version", name="uq_market_state_snapshot"
        ),
        Index("ix_market_state_instrument_timeframe_asof", "instrument_id", "timeframe", "as_of"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
