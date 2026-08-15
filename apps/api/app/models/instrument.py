from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Instrument(TimestampMixin, Base):
    __tablename__ = "instruments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    symbol: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    exchange: Mapped[str | None] = mapped_column(String(32), index=True)
    asset_class: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    market: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    tick_size: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    analysis_profile: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    metadata_record: Mapped[InstrumentMetadata | None] = relationship(
        back_populates="instrument", uselist=False, cascade="all, delete-orphan"
    )


class InstrumentMetadata(TimestampMixin, Base):
    __tablename__ = "instrument_metadata"

    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    provider_symbols: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    supported_timeframes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    instrument: Mapped[Instrument] = relationship(back_populates="metadata_record")
