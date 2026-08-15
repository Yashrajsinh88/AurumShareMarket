from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.engines.gold.schemas import Availability
from app.engines.india import (
    INDIA_INTELLIGENCE_ENGINE_VERSION,
    calculate_breadth,
    calculate_relative_strength,
    calculate_sector_rotation,
)
from app.engines.india.schemas import (
    ConstituentObservation,
    CorporateEventState,
    IndiaBreadthState,
    IndiaIndexState,
    IndiaIndicesState,
    IndiaMarketState,
    RelativeStrengthSnapshot,
    SectorRotationState,
    SectorSeriesObservation,
    StockUniverseMember,
    StockUniverseState,
)
from app.models.india import (
    IndiaBreadthSnapshotRecord,
    IndiaMarketStateRecord,
    RelativeStrengthSnapshotRecord,
    SectorRotationSnapshotRecord,
)
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.india_context import IndiaContextService
from app.services.structure import StructureService

logger = structlog.get_logger(__name__)

type TransportUpdate = tuple[str, dict[str, Any]]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(slots=True)
class InstrumentSeries:
    instrument: Instrument
    daily: list[Candle]
    current: Candle | None

    @property
    def attributes(self) -> dict[str, Any]:
        metadata = self.instrument.metadata_record
        return metadata.attributes if metadata is not None else {}

    @property
    def closes(self) -> list[Decimal]:
        values = [Decimal(item.close) for item in self.daily]
        if self.current is not None:
            values.append(Decimal(self.current.close))
        return values

    @property
    def daily_volumes(self) -> list[Decimal]:
        return [Decimal(item.volume) for item in self.daily if item.volume is not None]


class IndiaIntelligenceService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        structure_service: StructureService,
    ) -> None:
        self._session_factory = session_factory
        self._structure = structure_service
        self._context = IndiaContextService(session_factory)
        self._instrument_ids: dict[str, UUID] = {}
        self._state: IndiaMarketState | None = None

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            instruments = list(
                (
                    await session.scalars(
                        select(Instrument).where(
                            Instrument.market == "INDIA", Instrument.enabled.is_(True)
                        )
                    )
                ).all()
            )
            self._instrument_ids = {item.symbol: item.id for item in instruments}
        missing = {"NIFTY", "BANKNIFTY"} - self._instrument_ids.keys()
        if missing:
            raise RuntimeError(f"India intelligence requires {sorted(missing)}")
        try:
            as_of = self._structure.snapshot("NIFTY", Timeframe.M5).as_of
        except KeyError as exc:
            raise RuntimeError("NIFTY structure must initialize before India intelligence") from exc
        await self._calculate_and_persist(as_of)
        await logger.ainfo(
            "india_intelligence_initialized",
            engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
            instruments=len(self._instrument_ids),
            as_of=as_of.isoformat(),
        )

    async def process_candle(self, candle: NormalizedCandle) -> list[TransportUpdate]:
        if candle.instrument != "NIFTY" or candle.timeframe is not Timeframe.M5:
            return []
        state = await self._calculate_and_persist(candle.timestamp)
        compact = {
            "market": state.market,
            "as_of": state.as_of.isoformat(),
            "engine_version": state.engine_version,
            "nifty": str(state.indices.nifty.price) if state.indices.nifty.price else None,
            "banknifty": (
                str(state.indices.banknifty.price) if state.indices.banknifty.price else None
            ),
            "breadth": state.breadth.label.value,
            "breadth_coverage": str(state.breadth.coverage_percent),
            "strongest_sector": state.sector_rotation.strongest,
            "freshness": state.freshness.value,
            "quality": state.quality.value,
            "available": state.available,
        }
        return [
            ("india.state.update", compact),
            ("india.breadth.update", state.breadth.model_dump(mode="json")),
            (
                "india.sector_rotation.update",
                state.sector_rotation.model_dump(mode="json"),
            ),
        ]

    def state(self) -> IndiaMarketState:
        if self._state is None:
            raise KeyError("India market state is not initialized")
        return self._state

    def indices(self) -> IndiaIndicesState:
        return self.state().indices

    def universe(self) -> StockUniverseState:
        return self.state().universe

    def breadth(self) -> IndiaBreadthState:
        return self.state().breadth

    def sectors(self) -> SectorRotationState:
        return self.state().sector_rotation

    def relative_strength(self, symbol: str) -> RelativeStrengthSnapshot:
        normalized = symbol.strip().upper()
        try:
            return next(
                item for item in self.state().relative_strength if item.symbol == normalized
            )
        except StopIteration as exc:
            raise KeyError(normalized) from exc

    def corporate_events(self) -> CorporateEventState:
        return self.state().corporate_events

    async def _calculate_and_persist(self, as_of: datetime) -> IndiaMarketState:
        normalized_as_of = _utc(as_of)
        series = await self._load_series(normalized_as_of)
        observations = self._constituent_observations(series)
        universe = self._universe_state(series, observations, normalized_as_of)
        breadth = calculate_breadth(observations, normalized_as_of)

        nifty_series = series.get("NIFTY")
        if nifty_series is None:
            raise RuntimeError("NIFTY series is unavailable")
        benchmark_closes = nifty_series.closes
        sector_series = self._sector_series(series)
        rotation = calculate_sector_rotation(
            sector_series, benchmark_closes, observations, normalized_as_of
        )
        sector_closes = {item.index_symbol: item.closes for item in sector_series}
        companies = {
            item.instrument.symbol: item.instrument.display_name for item in series.values()
        }
        relative_strength = [
            calculate_relative_strength(
                observation=observation,
                company=companies[observation.symbol],
                as_of=normalized_as_of,
                benchmark_symbol="NIFTY",
                benchmark_closes=benchmark_closes,
                sector_benchmark_symbol=(
                    str(series[observation.symbol].attributes["sector_benchmark_symbol"])
                    if series[observation.symbol].attributes.get("sector_benchmark_symbol")
                    else None
                ),
                sector_closes=(
                    sector_closes.get(
                        str(series[observation.symbol].attributes["sector_benchmark_symbol"])
                    )
                    if series[observation.symbol].attributes.get("sector_benchmark_symbol")
                    else None
                ),
            )
            for observation in observations
        ]
        relative_strength.sort(
            key=lambda item: (item.score is None, -(item.score or 0), item.symbol)
        )
        indices = IndiaIndicesState(
            as_of=normalized_as_of,
            nifty=self._index_state(series.get("NIFTY"), normalized_as_of),
            banknifty=self._index_state(series.get("BANKNIFTY"), normalized_as_of),
        )
        events = await self._context.corporate_events(normalized_as_of)
        fii_dii = self._context.institutional_flow(normalized_as_of)
        limitations = [
            "The bundled NSE universe is deterministic historical demo coverage, not the "
            "full NIFTY 50.",
        ]
        for reason in (
            universe.reason,
            breadth.reason,
            rotation.reason,
            events.reason,
            fii_dii.reason,
        ):
            if reason:
                limitations.append(reason)
        state = IndiaMarketState(
            as_of=normalized_as_of,
            engine_version=INDIA_INTELLIGENCE_ENGINE_VERSION,
            available=(
                indices.nifty.available
                and indices.banknifty.available
                and breadth.availability is not Availability.UNAVAILABLE
            ),
            indices=indices,
            universe=universe,
            breadth=breadth,
            sector_rotation=rotation,
            relative_strength=relative_strength,
            corporate_events=events,
            fii_dii=fii_dii,
            freshness=indices.nifty.freshness,
            quality=(
                DataQuality.SUSPECT
                if DataQuality.SUSPECT
                in {indices.nifty.quality, indices.banknifty.quality, breadth.quality}
                else indices.nifty.quality
            ),
            limitations=list(dict.fromkeys(limitations)),
        )
        await self._persist(state)
        self._state = state
        return state

    async def _load_series(self, as_of: datetime) -> dict[str, InstrumentSeries]:
        async with self._session_factory() as session:
            instruments = list(
                (
                    await session.scalars(
                        select(Instrument)
                        .options(selectinload(Instrument.metadata_record))
                        .where(Instrument.market == "INDIA", Instrument.enabled.is_(True))
                        .order_by(Instrument.symbol)
                    )
                ).all()
            )
            ids = [item.id for item in instruments]
            daily_records = list(
                (
                    await session.scalars(
                        select(Candle)
                        .where(
                            Candle.instrument_id.in_(ids),
                            Candle.timeframe == Timeframe.D1.value,
                            Candle.timestamp <= as_of,
                            Candle.quality != DataQuality.INVALID.value,
                            Candle.freshness.not_in(
                                [Freshness.STALE.value, Freshness.UNAVAILABLE.value]
                            ),
                        )
                        .order_by(Candle.instrument_id, Candle.timestamp)
                    )
                ).all()
            )
            intraday_records = list(
                (
                    await session.scalars(
                        select(Candle)
                        .where(
                            Candle.instrument_id.in_(ids),
                            Candle.timeframe == Timeframe.M5.value,
                            Candle.timestamp <= as_of,
                            Candle.quality != DataQuality.INVALID.value,
                            Candle.freshness.not_in(
                                [Freshness.STALE.value, Freshness.UNAVAILABLE.value]
                            ),
                        )
                        .order_by(Candle.instrument_id, Candle.timestamp)
                    )
                ).all()
            )
        daily_by_id: dict[UUID, list[Candle]] = {item.id: [] for item in instruments}
        current_by_id: dict[UUID, Candle] = {}
        for record in daily_records:
            daily_by_id[record.instrument_id].append(record)
        for record in intraday_records:
            current_by_id[record.instrument_id] = record
        return {
            instrument.symbol: InstrumentSeries(
                instrument=instrument,
                daily=daily_by_id[instrument.id],
                current=current_by_id.get(instrument.id),
            )
            for instrument in instruments
        }

    @staticmethod
    def _constituent_observations(
        series: dict[str, InstrumentSeries],
    ) -> list[ConstituentObservation]:
        observations: list[ConstituentObservation] = []
        for item in series.values():
            if not item.attributes.get("breadth_eligible") or item.current is None:
                continue
            if not item.daily:
                continue
            observations.append(
                ConstituentObservation(
                    symbol=item.instrument.symbol,
                    sector=str(item.attributes.get("sector") or "UNCLASSIFIED"),
                    current_price=Decimal(item.current.close),
                    previous_close=Decimal(item.daily[-1].close),
                    closes=item.closes,
                    current_volume=(
                        Decimal(item.current.volume) if item.current.volume is not None else None
                    ),
                    volumes=item.daily_volumes,
                    freshness=Freshness(item.current.freshness),
                    quality=DataQuality(item.current.quality),
                )
            )
        return observations

    @staticmethod
    def _sector_series(series: dict[str, InstrumentSeries]) -> list[SectorSeriesObservation]:
        return [
            SectorSeriesObservation(
                sector=str(item.attributes["sector"]),
                index_symbol=item.instrument.symbol,
                closes=item.closes,
                volumes=item.daily_volumes,
                freshness=(
                    Freshness(item.current.freshness)
                    if item.current is not None
                    else Freshness.UNAVAILABLE
                ),
                quality=(
                    DataQuality(item.current.quality)
                    if item.current is not None
                    else DataQuality.UNAVAILABLE
                ),
            )
            for item in series.values()
            if item.attributes.get("rotation_eligible")
            and item.attributes.get("sector")
            and item.current is not None
            and item.daily
        ]

    @staticmethod
    def _universe_state(
        series: dict[str, InstrumentSeries],
        observations: list[ConstituentObservation],
        as_of: datetime,
    ) -> StockUniverseState:
        observed = {item.symbol: item for item in observations}
        equity_series = [
            item for item in series.values() if item.instrument.asset_class == "EQUITY"
        ]
        members = [
            StockUniverseMember(
                symbol=item.instrument.symbol,
                company=item.instrument.display_name,
                sector=str(item.attributes.get("sector") or "UNCLASSIFIED"),
                benchmark_symbol=str(item.attributes.get("benchmark_symbol") or "NIFTY"),
                sector_benchmark_symbol=(
                    str(item.attributes["sector_benchmark_symbol"])
                    if item.attributes.get("sector_benchmark_symbol")
                    else None
                ),
                breadth_eligible=bool(item.attributes.get("breadth_eligible")),
                available=item.instrument.symbol in observed,
                price=(
                    observed[item.instrument.symbol].current_price
                    if item.instrument.symbol in observed
                    else None
                ),
                freshness=(
                    observed[item.instrument.symbol].freshness
                    if item.instrument.symbol in observed
                    else Freshness.UNAVAILABLE
                ),
                quality=(
                    observed[item.instrument.symbol].quality
                    if item.instrument.symbol in observed
                    else DataQuality.UNAVAILABLE
                ),
                reason=(
                    None
                    if item.instrument.symbol in observed
                    else "No valid current and previous-close observations are available."
                ),
            )
            for item in equity_series
        ]
        available_count = sum(item.available for item in members)
        availability = (
            Availability.AVAILABLE
            if members and available_count == len(members)
            else Availability.PARTIAL
            if available_count
            else Availability.UNAVAILABLE
        )
        return StockUniverseState(
            as_of=as_of,
            availability=availability,
            expected_count=len(members),
            available_count=available_count,
            members=members,
            reason=(
                None
                if availability is Availability.AVAILABLE
                else "The configured stock universe has partial time-bounded coverage."
            ),
        )

    def _index_state(self, item: InstrumentSeries | None, as_of: datetime) -> IndiaIndexState:
        if item is None or item.current is None or not item.daily:
            symbol = item.instrument.symbol if item is not None else "UNAVAILABLE"
            display_name = item.instrument.display_name if item is not None else symbol
            return IndiaIndexState(
                symbol=symbol,
                display_name=display_name,
                as_of=as_of,
                available=False,
                reason="Current price or previous daily close is unavailable.",
            )
        price = Decimal(item.current.close)
        baseline = Decimal(item.daily[-1].close)
        change = price - baseline
        try:
            structure = self._structure.multi_timeframe(item.instrument.symbol)
        except KeyError:
            structure = None
        try:
            regime = self._structure.snapshot(item.instrument.symbol, Timeframe.M15).regime
        except KeyError:
            regime = None
        return IndiaIndexState(
            symbol=item.instrument.symbol,
            display_name=item.instrument.display_name,
            as_of=as_of,
            available=structure is not None,
            price=price,
            change=change,
            change_percent=(change / baseline * Decimal(100)) if baseline else None,
            structure=structure,
            regime=regime,
            source=item.current.source,
            freshness=Freshness(item.current.freshness),
            quality=DataQuality(item.current.quality),
            reason=None if structure is not None else "Deterministic structure is unavailable.",
        )

    async def _persist(self, state: IndiaMarketState) -> None:
        payload = state.model_dump(mode="json")
        async with self._session_factory() as session:
            market_record = await session.scalar(
                select(IndiaMarketStateRecord).where(
                    IndiaMarketStateRecord.market == "INDIA",
                    IndiaMarketStateRecord.engine_version == INDIA_INTELLIGENCE_ENGINE_VERSION,
                )
            )
            if market_record is None:
                session.add(
                    IndiaMarketStateRecord(
                        market="INDIA",
                        as_of=state.as_of,
                        engine_version=state.engine_version,
                        freshness=state.freshness.value,
                        data_quality=state.quality.value,
                        state_payload=payload,
                    )
                )
            else:
                market_record.as_of = state.as_of
                market_record.freshness = state.freshness.value
                market_record.data_quality = state.quality.value
                market_record.state_payload = payload

            breadth_record = await session.scalar(
                select(IndiaBreadthSnapshotRecord).where(
                    IndiaBreadthSnapshotRecord.universe == "AURUM_DEMO_NSE",
                    IndiaBreadthSnapshotRecord.engine_version == INDIA_INTELLIGENCE_ENGINE_VERSION,
                )
            )
            breadth_payload = state.breadth.model_dump(mode="json")
            if breadth_record is None:
                session.add(
                    IndiaBreadthSnapshotRecord(
                        universe="AURUM_DEMO_NSE",
                        as_of=state.as_of,
                        engine_version=state.engine_version,
                        coverage_percent=state.breadth.coverage_percent,
                        snapshot=breadth_payload,
                    )
                )
            else:
                breadth_record.as_of = state.as_of
                breadth_record.coverage_percent = state.breadth.coverage_percent
                breadth_record.snapshot = breadth_payload

            rotation_record = await session.scalar(
                select(SectorRotationSnapshotRecord).where(
                    SectorRotationSnapshotRecord.market == "INDIA",
                    SectorRotationSnapshotRecord.engine_version
                    == INDIA_INTELLIGENCE_ENGINE_VERSION,
                )
            )
            rotation_payload = state.sector_rotation.model_dump(mode="json")
            if rotation_record is None:
                session.add(
                    SectorRotationSnapshotRecord(
                        market="INDIA",
                        as_of=state.as_of,
                        engine_version=state.engine_version,
                        snapshot=rotation_payload,
                    )
                )
            else:
                rotation_record.as_of = state.as_of
                rotation_record.snapshot = rotation_payload

            for relative in state.relative_strength:
                instrument_id = self._instrument_ids[relative.symbol]
                relative_record = await session.scalar(
                    select(RelativeStrengthSnapshotRecord).where(
                        RelativeStrengthSnapshotRecord.instrument_id == instrument_id,
                        RelativeStrengthSnapshotRecord.engine_version
                        == INDIA_INTELLIGENCE_ENGINE_VERSION,
                    )
                )
                relative_payload = relative.model_dump(mode="json")
                if relative_record is None:
                    session.add(
                        RelativeStrengthSnapshotRecord(
                            instrument_id=instrument_id,
                            as_of=state.as_of,
                            engine_version=state.engine_version,
                            score=relative.score,
                            snapshot=relative_payload,
                        )
                    )
                else:
                    relative_record.as_of = state.as_of
                    relative_record.score = relative.score
                    relative_record.snapshot = relative_payload
            await session.commit()
