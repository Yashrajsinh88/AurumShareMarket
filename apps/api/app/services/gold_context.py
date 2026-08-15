from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold.schemas import (
    Availability,
    EconomicEvent,
    EconomicEventCalendar,
    EconomicEventStatus,
    EventImportance,
    GoldMacroState,
    MacroObservation,
)
from app.models.gold import EconomicEventRecord, MacroSeries, MacroValue
from app.providers.gold_context import GoldContextProvider, UnavailableGoldContextProvider
from app.schemas.common import DataQuality, Freshness

REQUIRED_GOLD_MACRO: tuple[tuple[str, str], ...] = (
    ("DXY", "Dollar context"),
    ("US2Y", "US 2Y yield"),
    ("US10Y", "US 10Y yield"),
    ("REAL_YIELD_10Y", "US 10Y real yield"),
    ("FED_EXPECTATIONS", "Fed expectations"),
    ("RISK_SENTIMENT", "Risk sentiment"),
    ("XAGUSD", "Silver confirmation"),
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _macro_direction(changes: dict[str, Decimal]) -> str:
    score = 0
    for code in ("DXY", "US2Y", "US10Y", "REAL_YIELD_10Y"):
        change = changes.get(code)
        if change is None or change == 0:
            continue
        score += 1 if change < 0 else -1
    if score >= 2:
        return "SUPPORTIVE"
    if score <= -2:
        return "RESTRICTIVE"
    return "MIXED" if score else "UNASSESSED"


class GoldContextService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        provider: GoldContextProvider | None = None,
    ) -> None:
        self._session_factory = session_factory
        self.provider = provider or UnavailableGoldContextProvider()

    async def macro_state(self, as_of: datetime) -> GoldMacroState:
        normalized_as_of = _utc(as_of)
        async with self._session_factory() as session:
            series = {
                item.code: item
                for item in (
                    await session.scalars(select(MacroSeries).where(MacroSeries.enabled.is_(True)))
                ).all()
            }
            components: list[MacroObservation] = []
            changes: dict[str, Decimal] = {}
            for code, label in REQUIRED_GOLD_MACRO:
                definition = series.get(code)
                if definition is None:
                    components.append(
                        MacroObservation(
                            code=code,
                            label=label,
                            available=False,
                            reason="Series is not configured by an authorized macro adapter.",
                        )
                    )
                    continue
                values = list(
                    (
                        await session.scalars(
                            select(MacroValue)
                            .where(
                                MacroValue.series_id == definition.id,
                                MacroValue.timestamp <= normalized_as_of,
                            )
                            .order_by(MacroValue.timestamp.desc())
                            .limit(2)
                        )
                    ).all()
                )
                if not values:
                    components.append(
                        MacroObservation(
                            code=code,
                            label=definition.display_name,
                            available=False,
                            unit=definition.unit,
                            frequency=definition.frequency,
                            source=definition.source,
                            reason="No observation exists at or before the market-state timestamp.",
                        )
                    )
                    continue
                latest = values[0]
                change = (
                    Decimal(latest.value) - Decimal(values[1].value) if len(values) > 1 else None
                )
                if change is not None:
                    changes[code] = change
                components.append(
                    MacroObservation(
                        code=code,
                        label=definition.display_name,
                        available=True,
                        value=Decimal(latest.value),
                        change=change,
                        unit=definition.unit,
                        frequency=definition.frequency,
                        source=latest.source,
                        observed_at=_utc(latest.source_timestamp),
                        received_at=_utc(latest.received_at),
                        freshness=Freshness(latest.freshness),
                        quality=DataQuality(latest.quality),
                    )
                )
        available_count = sum(item.available for item in components)
        availability = (
            Availability.AVAILABLE
            if available_count == len(components)
            else Availability.PARTIAL
            if available_count
            else Availability.UNAVAILABLE
        )
        limitations = [item.reason for item in components if item.reason]
        if not available_count and self.provider.descriptor.reason:
            limitations.append(self.provider.descriptor.reason)
        return GoldMacroState(
            as_of=normalized_as_of,
            availability=availability,
            state=_macro_direction(changes),
            components=components,
            limitations=limitations,
        )

    async def economic_events(
        self, as_of: datetime, horizon_days: int = 7
    ) -> EconomicEventCalendar:
        normalized_as_of = _utc(as_of)
        until = normalized_as_of + timedelta(days=horizon_days)
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(EconomicEventRecord)
                        .where(
                            EconomicEventRecord.scheduled_at >= normalized_as_of,
                            EconomicEventRecord.scheduled_at <= until,
                        )
                        .order_by(EconomicEventRecord.scheduled_at)
                    )
                ).all()
            )
        gold_records = [
            item
            for item in records
            if "XAUUSD" in {asset.upper() for asset in item.affected_assets}
        ]
        events = [
            EconomicEvent(
                id=str(record.id),
                name=record.name,
                category=record.category,
                scheduled_at=_utc(record.scheduled_at),
                importance=EventImportance(record.importance),
                previous=Decimal(record.previous) if record.previous is not None else None,
                consensus=Decimal(record.consensus) if record.consensus is not None else None,
                actual=Decimal(record.actual) if record.actual is not None else None,
                affected_assets=record.affected_assets,
                status=EconomicEventStatus(record.status),
                source=record.source,
                freshness=Freshness(record.freshness),
                quality=DataQuality(record.quality),
                metadata=record.event_metadata,
            )
            for record in gold_records
        ]
        if events:
            return EconomicEventCalendar(
                as_of=normalized_as_of,
                availability=Availability.AVAILABLE,
                events=events,
                source=events[0].source,
            )
        reason = self.provider.descriptor.reason
        availability = (
            Availability.AVAILABLE
            if self.provider.descriptor.available
            else Availability.UNAVAILABLE
        )
        return EconomicEventCalendar(
            as_of=normalized_as_of,
            availability=availability,
            events=[],
            source=self.provider.descriptor.name if self.provider.descriptor.available else None,
            reason=reason,
        )
