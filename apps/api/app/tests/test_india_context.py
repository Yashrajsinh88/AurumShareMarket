from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold.schemas import Availability
from app.engines.india.schemas import CorporateMateriality
from app.models.india import CorporateAnnouncementRecord
from app.schemas.common import DataQuality, Freshness
from app.services.india_context import IndiaContextService


async def test_official_event_repository_is_unavailable_when_unconfigured(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    state = await IndiaContextService(session_factory).corporate_events(
        datetime(2026, 8, 15, 10, tzinfo=UTC)
    )

    assert state.availability is Availability.UNAVAILABLE
    assert state.events == []
    assert state.reason is not None


async def test_corporate_event_query_is_time_bounded_and_does_not_estimate_impact(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    as_of = datetime(2026, 8, 15, 10, tzinfo=UTC)
    async with session_factory() as session:
        for event_id, published_at in (
            ("known", as_of - timedelta(hours=1)),
            ("future", as_of + timedelta(hours=1)),
        ):
            session.add(
                CorporateAnnouncementRecord(
                    provider_announcement_id=event_id,
                    symbol="RELIANCE",
                    company="Reliance Industries",
                    title="Official exchange filing",
                    category="GENERAL",
                    published_at=published_at,
                    source="authorized-test-source",
                    source_reference=f"source:{event_id}",
                    materiality=CorporateMateriality.UNKNOWN.value,
                    affected_segments=[],
                    estimated_financial_impact=None,
                    freshness=Freshness.LIVE.value,
                    quality=DataQuality.VALID.value,
                    announcement_metadata={},
                )
            )
        await session.commit()

    state = await IndiaContextService(session_factory).corporate_events(as_of)

    assert state.availability is Availability.AVAILABLE
    assert [event.source_reference for event in state.events] == ["source:known"]
    assert state.events[0].estimated_financial_impact is None
