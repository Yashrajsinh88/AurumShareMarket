from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OptionChainCapture(Base):
    __tablename__ = "option_chain_captures"
    __table_args__ = (Index("ix_option_capture_symbol_time", "symbol", "observed_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    underlying_key: Mapped[str] = mapped_column(String(100), nullable=False)
    expiry: Mapped[date] = mapped_column(Date, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    quote_time_status: Mapped[str] = mapped_column(String(24), nullable=False)
    contracts_saved: Mapped[int] = mapped_column(Integer, nullable=False)
    contracts_skipped: Mapped[int] = mapped_column(Integer, nullable=False)


class OptionQuoteSnapshot(Base):
    __tablename__ = "option_quote_snapshots"
    __table_args__ = (
        UniqueConstraint("capture_id", "contract_key", name="uq_option_capture_contract"),
        Index("ix_option_contract_time", "contract_key", "observed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    capture_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("option_chain_captures.id", ondelete="CASCADE"), nullable=False
    )
    contract_key: Mapped[str] = mapped_column(String(100), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expiry: Mapped[date] = mapped_column(Date, nullable=False)
    strike: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    side: Mapped[str] = mapped_column(String(2), nullable=False)
    spot: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    bid: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    ask: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    bid_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    ask_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    ltp: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    volume: Mapped[int | None] = mapped_column(Integer)
    oi: Mapped[int | None] = mapped_column(Integer)
    delta: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))
    iv: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))


class OrbPaperLog(Base):
    __tablename__ = "orb_paper_log"
    __table_args__ = (
        UniqueConstraint("session", "fingerprint", name="uq_orb_paper_transition"),
        Index("ix_orb_paper_log_time", "recorded_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session: Mapped[date] = mapped_column(Date, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class SweepPaperLog(Base):
    """Append-only state transitions; unique sequence protects concurrent retries."""

    __tablename__ = "sweep_paper_log"
    __table_args__ = (
        UniqueConstraint("session", "sequence", name="uq_sweep_session_sequence"),
        Index("ix_sweep_paper_session", "session", "sequence"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    session: Mapped[date] = mapped_column(Date, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
