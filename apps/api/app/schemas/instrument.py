from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class InstrumentMetadataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider_symbols: dict[str, str]
    supported_timeframes: list[str]
    attributes: dict[str, Any]


class InstrumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    display_name: str
    exchange: str | None
    asset_class: str
    market: str
    currency: str
    timezone: str
    tick_size: Decimal
    analysis_profile: str
    enabled: bool
    created_at: datetime
    updated_at: datetime
    metadata_record: InstrumentMetadataRead | None
