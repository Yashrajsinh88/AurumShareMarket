from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold.schemas import Availability
from app.engines.india.schemas import (
    CorporateAnnouncement,
    CorporateEventState,
    CorporateMateriality,
    IndiaCapabilityState,
)
from app.models.india import CorporateAnnouncementRecord
from app.providers.india_context import IndiaContextProvider, UnavailableIndiaContextProvider
from app.schemas.common import DataQuality, Freshness


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class IndiaContextService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        provider: IndiaContextProvider | None = None,
    ) -> None:
        self._session_factory = session_factory
        self.provider = provider or UnavailableIndiaContextProvider()

    async def corporate_events(
        self, as_of: datetime, lookback_days: int = 30
    ) -> CorporateEventState:
        normalized = _utc(as_of)
        since = normalized - timedelta(days=lookback_days)
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(CorporateAnnouncementRecord)
                        .where(
                            CorporateAnnouncementRecord.published_at >= since,
                            CorporateAnnouncementRecord.published_at <= normalized,
                        )
                        .order_by(CorporateAnnouncementRecord.published_at.desc())
                    )
                ).all()
            )
        events = [
            CorporateAnnouncement(
                id=str(record.id),
                symbol=record.symbol,
                company=record.company,
                title=record.title,
                category=record.category,
                published_at=_utc(record.published_at),
                source=record.source,
                source_reference=record.source_reference,
                attachment_reference=record.attachment_reference,
                materiality=CorporateMateriality(record.materiality),
                affected_segments=record.affected_segments,
                estimated_financial_impact=(
                    Decimal(record.estimated_financial_impact)
                    if record.estimated_financial_impact is not None
                    else None
                ),
                freshness=Freshness(record.freshness),
                quality=DataQuality(record.quality),
                metadata=record.announcement_metadata,
            )
            for record in records
        ]
        if events:
            return CorporateEventState(
                as_of=normalized,
                availability=Availability.AVAILABLE,
                events=events,
                source=events[0].source,
            )
        return CorporateEventState(
            as_of=normalized,
            availability=(
                Availability.AVAILABLE
                if self.provider.descriptor.announcements_available
                else Availability.UNAVAILABLE
            ),
            events=[],
            source=(
                self.provider.descriptor.name
                if self.provider.descriptor.announcements_available
                else None
            ),
            reason=self.provider.descriptor.reason,
        )

    def institutional_flow(self, as_of: datetime) -> IndiaCapabilityState:
        descriptor = self.provider.descriptor
        return IndiaCapabilityState(
            capability="FII_DII_FLOW",
            availability=(
                Availability.AVAILABLE
                if descriptor.institutional_flow_available
                else Availability.UNAVAILABLE
            ),
            as_of=_utc(as_of),
            source=descriptor.name if descriptor.institutional_flow_available else None,
            reason=None if descriptor.institutional_flow_available else descriptor.reason,
        )
