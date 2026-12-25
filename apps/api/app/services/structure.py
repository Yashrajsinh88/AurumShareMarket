from __future__ import annotations

from datetime import UTC
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.engines.market_structure import MarketStructureEngine, get_engine_config
from app.engines.market_structure.multi_timeframe import build_multi_timeframe_state
from app.engines.market_structure.schemas import (
    BreakoutEvent,
    LiquidityEvent,
    LiquidityLevel,
    MarketStructureSnapshot,
    MultiTimeframeState,
    RegimeState,
    StructureEvent,
)
from app.engines.market_structure.version import (
    MARKET_STRUCTURE_ENGINE_VERSION,
    deterministic_id,
)
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.structure import (
    BreakoutEventRecord,
    LiquidityEventRecord,
    LiquidityLevelRecord,
    MarketRegimeRecord,
    MarketStateSnapshotRecord,
    MarketStructureStateRecord,
    StructureEventRecord,
    SwingPointRecord,
)
from app.schemas.common import Timeframe
from app.schemas.market_data import NormalizedCandle

logger = structlog.get_logger(__name__)

type TransportUpdate = tuple[str, dict[str, Any]]


class StructureService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        warmup_candle_limit: int = 1000,
    ) -> None:
        if warmup_candle_limit < 1:
            raise ValueError("warmup_candle_limit must be positive")
        self._session_factory = session_factory
        self._warmup_candle_limit = warmup_candle_limit
        self._engines: dict[tuple[str, Timeframe], MarketStructureEngine] = {}
        self._instrument_ids: dict[str, UUID] = {}

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            instruments = list(
                (
                    await session.scalars(
                        select(Instrument).options(selectinload(Instrument.metadata_record))
                    )
                ).all()
            )
            for instrument in instruments:
                metadata = instrument.metadata_record
                if metadata is not None and not metadata.attributes.get(
                    "deterministic_market_structure", True
                ):
                    continue
                self._instrument_ids[instrument.symbol] = instrument.id
                for timeframe in Timeframe:
                    engine = MarketStructureEngine(
                        instrument=instrument.symbol,
                        timeframe=timeframe,
                        config=get_engine_config(instrument.analysis_profile),
                        tick_size=Decimal(instrument.tick_size),
                    )
                    records = list(
                        (
                            await session.scalars(
                                select(Candle)
                                .where(
                                    Candle.instrument_id == instrument.id,
                                    Candle.timeframe == timeframe.value,
                                )
                                .order_by(Candle.timestamp.desc())
                                .limit(self._warmup_candle_limit)
                            )
                        ).all()
                    )
                    if records:
                        records.reverse()
                        engine.replay(
                            [
                                self._normalized_candle(instrument.symbol, record)
                                for record in records
                            ]
                        )
                        await self._persist_engine(session, instrument.id, engine)
                    self._engines[(instrument.symbol, timeframe)] = engine
            await session.commit()
        await logger.ainfo(
            "structure_engine_initialized",
            engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
            engine_count=len(self._engines),
        )

    def supports(self, symbol: str, timeframe: Timeframe) -> bool:
        return (symbol.strip().upper(), timeframe) in self._engines

    async def process_candle(self, candle: NormalizedCandle) -> list[TransportUpdate]:
        engine = self._engines.get((candle.instrument, candle.timeframe))
        if engine is None:
            raise KeyError(
                f"structure engine unavailable for {candle.instrument} {candle.timeframe}"
            )
        state = engine.state
        counts = (
            len(state.structure_events),
            len(state.liquidity_events),
            len(state.breakout_events),
        )
        previous_regime = state.regimes[-1].regime if state.regimes else None
        snapshot = engine.process_candle(candle)
        instrument_id = self._instrument_ids[candle.instrument]
        async with self._session_factory() as session:
            await self._persist_engine(session, instrument_id, engine)
            await session.commit()

        updates: list[TransportUpdate] = [
            ("structure.update", self._compact_snapshot(snapshot)),
            ("market_state.update", self._compact_snapshot(snapshot)),
        ]
        for structure_event in state.structure_events[counts[0] :]:
            updates.append(("structure.event", structure_event.model_dump(mode="json")))
        for liquidity_event in state.liquidity_events[counts[1] :]:
            updates.append(("liquidity.event", liquidity_event.model_dump(mode="json")))
        for breakout_event in state.breakout_events[counts[2] :]:
            updates.append(("breakout.event", breakout_event.model_dump(mode="json")))
        if state.liquidity_levels:
            updates.append(
                (
                    "liquidity.update",
                    {
                        "timeframe": candle.timeframe.value,
                        "levels": [
                            item.model_dump(mode="json") for item in state.liquidity_levels[-12:]
                        ],
                    },
                )
            )
        if state.breakout_events:
            updates.append(("breakout.update", state.breakout_events[-1].model_dump(mode="json")))
        if state.regimes and state.regimes[-1].regime != previous_regime:
            updates.append(("regime.update", state.regimes[-1].model_dump(mode="json")))
        return updates

    def snapshot(self, symbol: str, timeframe: Timeframe) -> MarketStructureSnapshot:
        engine = self._engines.get((symbol.strip().upper(), timeframe))
        if engine is None or not engine.state.candles:
            raise KeyError(symbol)
        return engine.snapshot()

    def multi_timeframe(self, symbol: str) -> MultiTimeframeState:
        normalized = symbol.strip().upper()
        snapshots = {
            timeframe: engine.snapshot()
            for (engine_symbol, timeframe), engine in self._engines.items()
            if engine_symbol == normalized and engine.state.candles
        }
        if not snapshots:
            raise KeyError(symbol)
        return build_multi_timeframe_state(normalized, snapshots)

    def structure_events(
        self, symbol: str, timeframe: Timeframe | None, limit: int
    ) -> list[StructureEvent]:
        normalized = symbol.strip().upper()
        items: list[StructureEvent] = []
        for (engine_symbol, engine_timeframe), engine in self._engines.items():
            if engine_symbol == normalized and (timeframe is None or timeframe is engine_timeframe):
                items.extend(engine.state.structure_events)
        return sorted(items, key=lambda item: item.confirmed_at)[-limit:]

    def liquidity_levels(self, symbol: str, timeframe: Timeframe | None) -> list[LiquidityLevel]:
        normalized = symbol.strip().upper()
        items: list[LiquidityLevel] = []
        for (engine_symbol, engine_timeframe), engine in self._engines.items():
            if engine_symbol == normalized and (timeframe is None or timeframe is engine_timeframe):
                items.extend(engine.state.liquidity_levels)
        return sorted(items, key=lambda item: item.confirmed_at)[-500:]

    def liquidity_events(
        self, symbol: str, timeframe: Timeframe | None, limit: int
    ) -> list[LiquidityEvent]:
        normalized = symbol.strip().upper()
        items: list[LiquidityEvent] = []
        for (engine_symbol, engine_timeframe), engine in self._engines.items():
            if engine_symbol == normalized and (timeframe is None or timeframe is engine_timeframe):
                items.extend(engine.state.liquidity_events)
        return sorted(items, key=lambda item: item.confirmed_at)[-limit:]

    def breakout_events(
        self, symbol: str, timeframe: Timeframe | None, limit: int
    ) -> list[BreakoutEvent]:
        normalized = symbol.strip().upper()
        items: list[BreakoutEvent] = []
        for (engine_symbol, engine_timeframe), engine in self._engines.items():
            if engine_symbol == normalized and (timeframe is None or timeframe is engine_timeframe):
                items.extend(engine.state.breakout_events)
        return sorted(items, key=lambda item: item.confirmed_at)[-limit:]

    def regime(self, symbol: str, timeframe: Timeframe) -> RegimeState:
        engine = self._engines.get((symbol.strip().upper(), timeframe))
        if engine is None or not engine.state.regimes:
            raise KeyError(symbol)
        return engine.state.regimes[-1]

    async def _persist_engine(
        self,
        session: AsyncSession,
        instrument_id: UUID,
        engine: MarketStructureEngine,
    ) -> None:
        state = engine.state
        if not state.candles:
            return
        if session.get_bind().dialect.name == "postgresql":
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 2002002})
        snapshot = engine.snapshot()
        existing_swing_ids = set(
            await session.scalars(
                select(SwingPointRecord.engine_event_id).where(
                    SwingPointRecord.instrument_id == instrument_id,
                    SwingPointRecord.timeframe == state.timeframe.value,
                    SwingPointRecord.engine_version == MARKET_STRUCTURE_ENGINE_VERSION,
                )
            )
        )
        session.add_all(
            [
                SwingPointRecord(
                    id=UUID(swing.id),
                    engine_event_id=swing.id,
                    instrument_id=instrument_id,
                    timeframe=swing.timeframe.value,
                    swing_type=swing.swing_type.value,
                    structure_class=swing.structure_class.value,
                    swing_label=swing.label.value,
                    price=swing.price,
                    pivot_timestamp=swing.pivot_timestamp,
                    confirmed_at=swing.confirmed_at,
                    detected_at=swing.detected_at,
                    strength=swing.strength,
                    engine_version=swing.engine_version,
                    event_metadata={"atr": str(swing.atr)},
                )
                for swing in {item.id: item for item in state.swings}.values()
                if swing.id not in existing_swing_ids
            ]
        )
        existing_structure_ids = set(
            await session.scalars(
                select(StructureEventRecord.engine_event_id).where(
                    StructureEventRecord.instrument_id == instrument_id,
                    StructureEventRecord.timeframe == state.timeframe.value,
                    StructureEventRecord.engine_version == MARKET_STRUCTURE_ENGINE_VERSION,
                )
            )
        )
        session.add_all(
            [
                StructureEventRecord(
                    id=UUID(structure_event.id),
                    engine_event_id=structure_event.id,
                    instrument_id=instrument_id,
                    timeframe=structure_event.timeframe.value,
                    event_type=structure_event.event_type.value,
                    structure_class=structure_event.structure_class.value,
                    level=structure_event.broken_level,
                    price=structure_event.break_close,
                    occurred_at=structure_event.occurred_at,
                    confirmed_at=structure_event.confirmed_at,
                    quality=structure_event.quality,
                    engine_version=structure_event.engine_version,
                    event_metadata=structure_event.model_dump(mode="json"),
                )
                for structure_event in {item.id: item for item in state.structure_events}.values()
                if structure_event.id not in existing_structure_ids
            ]
        )
        existing_levels = {
            record.engine_event_id: record
            for record in await session.scalars(
                select(LiquidityLevelRecord).where(
                    LiquidityLevelRecord.instrument_id == instrument_id,
                    LiquidityLevelRecord.timeframe == state.timeframe.value,
                    LiquidityLevelRecord.engine_version == MARKET_STRUCTURE_ENGINE_VERSION,
                )
            )
        }
        new_levels: list[LiquidityLevelRecord] = []
        for level in state.liquidity_levels:
            existing_level = existing_levels.get(level.id)
            if existing_level is not None:
                existing_level.lower_bound = level.lower_bound
                existing_level.upper_bound = level.upper_bound
                existing_level.reference_price = level.reference_price
                existing_level.strength = level.strength
                existing_level.touch_count = level.touch_count
                existing_level.status = level.status.value
                existing_level.event_metadata = level.model_dump(mode="json")
                continue
            new_levels.append(
                LiquidityLevelRecord(
                    id=UUID(level.id),
                    engine_event_id=level.id,
                    instrument_id=instrument_id,
                    timeframe=level.timeframe.value,
                    source_type=level.source_type.value,
                    lower_bound=level.lower_bound,
                    upper_bound=level.upper_bound,
                    reference_price=level.reference_price,
                    strength=level.strength,
                    touch_count=level.touch_count,
                    confirmed_at=level.confirmed_at,
                    status=level.status.value,
                    engine_version=level.engine_version,
                    event_metadata=level.model_dump(mode="json"),
                )
            )
        session.add_all(new_levels)
        existing_liquidity_event_ids = set(
            await session.scalars(
                select(LiquidityEventRecord.engine_event_id).where(
                    LiquidityEventRecord.instrument_id == instrument_id,
                    LiquidityEventRecord.timeframe == state.timeframe.value,
                    LiquidityEventRecord.engine_version == MARKET_STRUCTURE_ENGINE_VERSION,
                )
            )
        )
        session.add_all(
            [
                LiquidityEventRecord(
                    id=UUID(liquidity_event.id),
                    engine_event_id=liquidity_event.id,
                    instrument_id=instrument_id,
                    timeframe=liquidity_event.timeframe.value,
                    event_type=liquidity_event.event_type.value,
                    level_id=liquidity_event.level_id,
                    level=liquidity_event.level,
                    extreme=liquidity_event.extreme,
                    status=liquidity_event.status.value,
                    occurred_at=liquidity_event.occurred_at,
                    confirmed_at=liquidity_event.confirmed_at,
                    strength=liquidity_event.strength,
                    engine_version=liquidity_event.engine_version,
                    event_metadata=liquidity_event.model_dump(mode="json"),
                )
                for liquidity_event in {item.id: item for item in state.liquidity_events}.values()
                if liquidity_event.id not in existing_liquidity_event_ids
            ]
        )
        existing_breakout_ids = set(
            await session.scalars(
                select(BreakoutEventRecord.engine_event_id).where(
                    BreakoutEventRecord.instrument_id == instrument_id,
                    BreakoutEventRecord.timeframe == state.timeframe.value,
                    BreakoutEventRecord.engine_version == MARKET_STRUCTURE_ENGINE_VERSION,
                )
            )
        )
        session.add_all(
            [
                BreakoutEventRecord(
                    id=UUID(breakout_event.id),
                    engine_event_id=breakout_event.id,
                    instrument_id=instrument_id,
                    timeframe=breakout_event.timeframe.value,
                    state=breakout_event.state.value,
                    level_id=breakout_event.level_id,
                    level=breakout_event.level,
                    close=breakout_event.close,
                    occurred_at=breakout_event.occurred_at,
                    confirmed_at=breakout_event.confirmed_at,
                    quality=breakout_event.quality,
                    engine_version=breakout_event.engine_version,
                    event_metadata=breakout_event.model_dump(mode="json"),
                )
                for breakout_event in {item.id: item for item in state.breakout_events}.values()
                if breakout_event.id not in existing_breakout_ids
            ]
        )
        if state.regimes:
            regime = state.regimes[-1]
            regime_id = UUID(regime.id)
            if await session.get(MarketRegimeRecord, regime_id) is None:
                session.add(
                    MarketRegimeRecord(
                        id=UUID(regime.id),
                        instrument_id=instrument_id,
                        timeframe=regime.timeframe.value,
                        regime=regime.regime.value,
                        as_of=regime.as_of,
                        atr_percentile=regime.atr_percentile,
                        directional_efficiency=regime.directional_efficiency,
                        engine_version=regime.engine_version,
                    )
                )
        state_id = UUID(
            deterministic_id(
                MARKET_STRUCTURE_ENGINE_VERSION,
                instrument_id,
                state.timeframe,
                "current-state",
            )
        )
        current = await session.get(MarketStructureStateRecord, state_id)
        payload = snapshot.model_dump(mode="json")
        if current is None:
            session.add(
                MarketStructureStateRecord(
                    id=state_id,
                    instrument_id=instrument_id,
                    timeframe=state.timeframe.value,
                    external_structure=state.external_structure.value,
                    internal_structure=state.internal_structure.value,
                    as_of=snapshot.as_of,
                    freshness=snapshot.freshness.value,
                    data_quality=snapshot.data_quality.value,
                    engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
                    state_payload=payload,
                )
            )
        else:
            current.external_structure = state.external_structure.value
            current.internal_structure = state.internal_structure.value
            current.as_of = snapshot.as_of
            current.freshness = snapshot.freshness.value
            current.data_quality = snapshot.data_quality.value
            current.state_payload = payload
        snapshot_id = UUID(
            deterministic_id(
                MARKET_STRUCTURE_ENGINE_VERSION,
                instrument_id,
                state.timeframe,
                snapshot.as_of.isoformat(),
                "snapshot",
            )
        )
        if await session.get(MarketStateSnapshotRecord, snapshot_id) is None:
            session.add(
                MarketStateSnapshotRecord(
                    id=snapshot_id,
                    instrument_id=instrument_id,
                    timeframe=state.timeframe.value,
                    as_of=snapshot.as_of,
                    engine_version=MARKET_STRUCTURE_ENGINE_VERSION,
                    snapshot=payload,
                )
            )

    @staticmethod
    def _compact_snapshot(snapshot: MarketStructureSnapshot) -> dict[str, Any]:
        return {
            "instrument": snapshot.instrument,
            "timeframe": snapshot.timeframe.value,
            "as_of": snapshot.as_of.isoformat(),
            "engine_version": snapshot.engine_version,
            "external_structure": snapshot.external_structure.value,
            "internal_structure": snapshot.internal_structure.value,
            "regime": snapshot.regime.value,
            "last_bos": snapshot.last_bos.model_dump(mode="json") if snapshot.last_bos else None,
            "last_choch": snapshot.last_choch.model_dump(mode="json")
            if snapshot.last_choch
            else None,
            "breakout_state": snapshot.breakout_state.value,
            "freshness": snapshot.freshness.value,
            "data_quality": snapshot.data_quality.value,
            "available": snapshot.available,
            "unavailable_reason": snapshot.unavailable_reason,
        }

    @staticmethod
    def _normalized_candle(symbol: str, candle: Candle) -> NormalizedCandle:
        timestamp = (
            candle.timestamp.replace(tzinfo=UTC)
            if candle.timestamp.tzinfo is None
            else candle.timestamp.astimezone(UTC)
        )
        received_at = (
            candle.received_at.replace(tzinfo=UTC)
            if candle.received_at.tzinfo is None
            else candle.received_at.astimezone(UTC)
        )
        return NormalizedCandle(
            instrument=symbol,
            timeframe=Timeframe(candle.timeframe),
            timestamp=timestamp,
            open=Decimal(candle.open),
            high=Decimal(candle.high),
            low=Decimal(candle.low),
            close=Decimal(candle.close),
            volume=Decimal(candle.volume) if candle.volume is not None else None,
            source=candle.source,
            received_at=received_at,
            latency_ms=candle.latency_ms,
            freshness=candle.freshness,
            quality=candle.quality,
            data_mode=candle.data_mode,
        )
