from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.engines.data_quality import DataQualityEngine, DataQualityError
from app.schemas.common import DataMode, DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote


def quote(timestamp: datetime, value: str = "100") -> NormalizedQuote:
    return NormalizedQuote(
        instrument="XAUUSD",
        value=Decimal(value),
        source="test_provider",
        source_timestamp=timestamp,
        received_at=datetime.now(UTC),
        latency_ms=2,
        freshness=Freshness.LIVE,
        quality=DataQuality.VALID,
        data_mode=DataMode.LIVE,
    )


@pytest.mark.asyncio
async def test_duplicate_and_timestamp_reversal_are_rejected() -> None:
    engine = DataQualityEngine(abnormal_price_change_ratio=0.2)
    timestamp = datetime.now(UTC)
    await engine.validate_quote(quote(timestamp))
    with pytest.raises(DataQualityError, match="duplicate") as duplicate:
        await engine.validate_quote(quote(timestamp))
    assert duplicate.value.code == "DUPLICATE_TICK"
    with pytest.raises(DataQualityError, match="backwards") as reversal:
        await engine.validate_quote(quote(timestamp - timedelta(seconds=1)))
    assert reversal.value.code == "TIMESTAMP_REVERSAL"


@pytest.mark.asyncio
async def test_abnormal_spike_is_rejected() -> None:
    engine = DataQualityEngine(abnormal_price_change_ratio=0.1)
    timestamp = datetime.now(UTC)
    await engine.validate_quote(quote(timestamp, "100"))
    with pytest.raises(DataQualityError) as spike:
        await engine.validate_quote(quote(timestamp + timedelta(seconds=1), "125"))
    assert spike.value.code == "ABNORMAL_SPIKE"


def test_demo_is_always_historical_and_live_data_can_be_stale() -> None:
    old = datetime.now(UTC) - timedelta(minutes=5)
    assert (
        DataQualityEngine.classify_freshness(DataMode.DEMO, datetime.now(UTC), 15)
        is Freshness.HISTORICAL
    )
    assert DataQualityEngine.classify_freshness(DataMode.LIVE, old, 15) is Freshness.STALE


def test_impossible_ohlc_is_rejected_before_ingestion() -> None:
    with pytest.raises(ValidationError, match="high must be"):
        NormalizedCandle(
            instrument="XAUUSD",
            timeframe=Timeframe.M5,
            timestamp=datetime.now(UTC),
            open=Decimal("100"),
            high=Decimal("99"),
            low=Decimal("98"),
            close=Decimal("101"),
            volume=Decimal("10"),
            source="test",
            received_at=datetime.now(UTC),
            latency_ms=1,
            freshness=Freshness.LIVE,
            quality=DataQuality.VALID,
            data_mode=DataMode.LIVE,
        )
