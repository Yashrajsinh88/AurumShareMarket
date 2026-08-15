from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold.schemas import Availability, EconomicEventStatus, EventImportance
from app.models.gold import EconomicEventRecord, MacroSeries, MacroValue
from app.schemas.common import DataQuality, Freshness
from app.services.gold_context import GoldContextService


async def test_context_is_unavailable_when_no_authorized_data_is_stored(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    as_of = datetime(2026, 7, 15, 12, tzinfo=UTC)
    context = GoldContextService(session_factory)

    macro = await context.macro_state(as_of)
    events = await context.economic_events(as_of)

    assert macro.availability is Availability.UNAVAILABLE
    assert macro.state == "UNASSESSED"
    assert all(not item.available and item.value is None for item in macro.components)
    assert events.availability is Availability.UNAVAILABLE
    assert events.events == []


async def test_context_uses_only_stored_observations_and_gold_events(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    as_of = datetime(2026, 7, 15, 12, tzinfo=UTC)
    async with session_factory() as session:
        series = MacroSeries(
            code="DXY",
            display_name="US Dollar Index",
            unit="index",
            frequency="DAILY",
            source="test-macro",
            enabled=True,
        )
        session.add(series)
        await session.flush()
        for offset, value in ((-2, "101.25"), (-1, "100.75")):
            observed_at = as_of + timedelta(hours=offset)
            session.add(
                MacroValue(
                    series_id=series.id,
                    timestamp=observed_at,
                    value=Decimal(value),
                    source="test-macro",
                    source_timestamp=observed_at,
                    received_at=observed_at,
                    freshness=Freshness.LIVE.value,
                    quality=DataQuality.VALID.value,
                )
            )
        session.add(
            EconomicEventRecord(
                provider_event_id="event-1",
                name="US CPI",
                category="INFLATION",
                scheduled_at=as_of + timedelta(minutes=30),
                importance=EventImportance.HIGH.value,
                previous=Decimal("2.8"),
                consensus=Decimal("2.7"),
                actual=None,
                affected_assets=["XAUUSD", "DXY"],
                status=EconomicEventStatus.UPCOMING.value,
                source="test-calendar",
                received_at=as_of,
                freshness=Freshness.LIVE.value,
                quality=DataQuality.VALID.value,
                event_metadata={"country": "US"},
            )
        )
        await session.commit()

    context = GoldContextService(session_factory)
    macro = await context.macro_state(as_of)
    events = await context.economic_events(as_of)

    dxy = next(item for item in macro.components if item.code == "DXY")
    assert macro.availability is Availability.PARTIAL
    assert dxy.value == Decimal("100.75")
    assert dxy.change == Decimal("-0.5")
    assert events.availability is Availability.AVAILABLE
    assert len(events.events) == 1
    assert events.events[0].actual is None
    assert events.events[0].name == "US CPI"
