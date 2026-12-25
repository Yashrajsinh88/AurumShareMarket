from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold import (
    GOLD_INTELLIGENCE_ENGINE_VERSION,
    GoldSessionEngine,
    build_gold_analysis,
    evaluate_event_mode,
)
from app.engines.gold.schemas import (
    Availability,
    CapabilityState,
    EconomicEventCalendar,
    GoldAnalysis,
    GoldBreakoutContext,
    GoldMacroState,
    GoldMarketState,
    GoldSessionsSnapshot,
    StructuralLiquidityContext,
)
from app.engines.market_structure.schemas import LiquidityStatus
from app.models.gold import (
    GoldMarketStateRecord,
    GoldSessionSnapshotRecord,
)
from app.models.instrument import Instrument
from app.models.market_data import Candle, Quote
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.schemas.market_data import NormalizedCandle, NormalizedQuote
from app.services.gold_context import GoldContextService
from app.services.structure import StructureService

logger = structlog.get_logger(__name__)

type TransportUpdate = tuple[str, dict[str, Any]]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class GoldIntelligenceService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        structure_service: StructureService,
        event_mode_lead_minutes: int = 60,
        enabled: bool = True,
    ) -> None:
        self._enabled = enabled
        self._session_factory = session_factory
        self._structure = structure_service
        self._context = GoldContextService(session_factory)
        self._sessions = GoldSessionEngine()
        self._event_mode_lead_minutes = event_mode_lead_minutes
        self._instrument_id: UUID | None = None
        self._state: GoldMarketState | None = None
        self._macro: GoldMacroState | None = None
        self._events_loaded_at: datetime | None = None

    async def initialize(self) -> None:
        if not self._enabled:
            return
        async with self._session_factory() as session:
            instrument = await session.scalar(
                select(Instrument).where(Instrument.symbol == "XAUUSD")
            )
            if instrument is None:
                raise RuntimeError("XAUUSD must exist before Gold intelligence initializes")
            self._instrument_id = instrument.id
        try:
            as_of = self._structure.snapshot("XAUUSD", Timeframe.M5).as_of
        except KeyError:
            await logger.ainfo("gold_intelligence_unavailable", reason="No Gold candle history")
            return
        await self._calculate_and_persist(as_of)
        await logger.ainfo(
            "gold_intelligence_initialized",
            engine_version=GOLD_INTELLIGENCE_ENGINE_VERSION,
            as_of=as_of.isoformat(),
        )

    async def process_candle(self, candle: NormalizedCandle) -> list[TransportUpdate]:
        if candle.instrument != "XAUUSD" or candle.timeframe is not Timeframe.M5:
            return []
        state = await self._calculate_and_persist(candle.timestamp)
        compact = {
            "instrument": state.instrument,
            "as_of": state.as_of.isoformat(),
            "engine_version": state.engine_version,
            "price": str(state.quote.value) if state.quote else None,
            "higher_timeframe": state.structure.higher_timeframe if state.structure else None,
            "intraday": state.structure.intraday if state.structure else None,
            "regime": state.spot_state.regime.value if state.spot_state else None,
            "breakout": state.breakout.state,
            "event_mode": state.event_mode.status.value,
            "freshness": state.freshness.value,
            "data_quality": state.data_quality.value,
            "available": state.available,
        }
        return [
            ("gold.state.update", compact),
            ("gold.session.update", state.sessions.model_dump(mode="json")),
            ("gold.event_mode.update", state.event_mode.model_dump(mode="json")),
        ]

    @property
    def initialized(self) -> bool:
        return self._state is not None

    def state(self) -> GoldMarketState:
        if self._state is None:
            raise KeyError("Gold market state is not initialized")
        return self._state

    def sessions(self) -> GoldSessionsSnapshot:
        return self.state().sessions

    def macro(self) -> GoldMacroState:
        return self.state().macro

    def events(self) -> EconomicEventCalendar:
        return self.state().economic_events

    def analysis(self) -> GoldAnalysis:
        return build_gold_analysis(self.state())

    async def _calculate_and_persist(self, as_of: datetime) -> GoldMarketState:
        if self._instrument_id is None:
            raise RuntimeError("Gold service is not initialized")
        normalized_as_of = _utc(as_of)
        spot_state = None
        structure = None
        try:
            spot_state = self._structure.snapshot("XAUUSD", Timeframe.M15)
            structure = self._structure.multi_timeframe("XAUUSD")
        except KeyError:
            await logger.awarning("gold_structure_unavailable", as_of=normalized_as_of.isoformat())

        liquidity_levels = self._structure.liquidity_levels("XAUUSD", None)
        liquidity_events = self._structure.liquidity_events("XAUUSD", None, 100)
        breakout_events = self._structure.breakout_events("XAUUSD", None, 100)
        async with self._session_factory() as session:
            candles = await self._candles(session, normalized_as_of)
            quote = await self._quote(session, normalized_as_of)
            price_change, price_change_percent = await self._price_change(
                session, normalized_as_of, quote
            )
        sessions = self._sessions.calculate(
            candles, liquidity_events, breakout_events, normalized_as_of
        )
        now = datetime.now(UTC)
        if (
            self._macro is None
            or self._events_loaded_at is None
            or now - self._events_loaded_at >= timedelta(minutes=1)
        ):
            self._macro = await self._context.macro_state(normalized_as_of)
            events = await self._context.economic_events(normalized_as_of)
            self._events_loaded_at = now
        else:
            events = (
                self._state.economic_events
                if self._state
                else await self._context.economic_events(normalized_as_of)
            )
        macro = self._macro
        if macro is None:
            raise RuntimeError("Gold macro state was not initialized")
        event_mode = evaluate_event_mode(
            events,
            normalized_as_of,
            spot_state.regime.value if spot_state else None,
            self._event_mode_lead_minutes,
        )
        price = Decimal(quote.value) if quote else Decimal(0)
        active_levels = [
            level
            for level in liquidity_levels
            if level.status in {LiquidityStatus.ACTIVE, LiquidityStatus.RECLAIM_PENDING}
        ]
        nearest_above = min(
            (level for level in active_levels if level.reference_price >= price),
            key=lambda item: item.reference_price,
            default=None,
        )
        nearest_below = max(
            (level for level in active_levels if level.reference_price < price),
            key=lambda item: item.reference_price,
            default=None,
        )
        latest_breakout = breakout_events[-1] if breakout_events else None
        freshness = (
            spot_state.freshness
            if spot_state is not None
            else quote.freshness
            if quote is not None
            else Freshness.UNAVAILABLE
        )
        quality = (
            spot_state.data_quality
            if spot_state is not None
            else quote.quality
            if quote is not None
            else DataQuality.UNAVAILABLE
        )
        limitations = [
            "COMEX exchange liquidity, depth, and open interest are unavailable without "
            "a licensed feed.",
            *macro.limitations,
        ]
        if events.availability is Availability.UNAVAILABLE:
            limitations.append(events.reason or "Economic event calendar is unavailable.")
        limitations.append(
            "No AI analysis provider is configured; the analyst response is a "
            "deterministic evidence briefing."
        )
        state = GoldMarketState(
            as_of=normalized_as_of,
            engine_version=GOLD_INTELLIGENCE_ENGINE_VERSION,
            available=quote is not None and spot_state is not None,
            quote=quote,
            price_change=price_change,
            price_change_percent=price_change_percent,
            structure=structure,
            spot_state=spot_state,
            structural_liquidity=StructuralLiquidityContext(
                nearest_above=nearest_above,
                nearest_below=nearest_below,
                recent_sweep=liquidity_events[-1] if liquidity_events else None,
            ),
            comex_exchange_liquidity=CapabilityState(
                capability="COMEX_EXCHANGE_LIQUIDITY",
                scope="COMEX FUTURES ONLY",
                availability=Availability.UNAVAILABLE,
                as_of=normalized_as_of,
                reason=(
                    "No licensed COMEX trades, depth, volume, or open-interest adapter "
                    "is configured."
                ),
            ),
            breakout=GoldBreakoutContext(
                state=latest_breakout.state.value if latest_breakout else "NONE",
                quality=latest_breakout.quality if latest_breakout else None,
                event=latest_breakout,
            ),
            sessions=sessions,
            macro=macro,
            economic_events=events,
            event_mode=event_mode,
            freshness=freshness,
            data_quality=quality,
            limitations=list(dict.fromkeys(limitations)),
        )
        await self._persist(state)
        self._state = state
        return state

    async def _persist(self, state: GoldMarketState) -> None:
        if self._instrument_id is None:
            raise RuntimeError("Gold service is not initialized")
        async with self._session_factory() as session:
            record = await session.scalar(
                select(GoldMarketStateRecord).where(
                    GoldMarketStateRecord.instrument_id == self._instrument_id,
                    GoldMarketStateRecord.engine_version == GOLD_INTELLIGENCE_ENGINE_VERSION,
                )
            )
            payload = state.model_dump(mode="json")
            if record is None:
                session.add(
                    GoldMarketStateRecord(
                        instrument_id=self._instrument_id,
                        as_of=state.as_of,
                        engine_version=state.engine_version,
                        freshness=state.freshness.value,
                        data_quality=state.data_quality.value,
                        state_payload=payload,
                    )
                )
            else:
                record.as_of = state.as_of
                record.freshness = state.freshness.value
                record.data_quality = state.data_quality.value
                record.state_payload = payload
            for session_state in state.sessions.sessions:
                session_record = await session.scalar(
                    select(GoldSessionSnapshotRecord).where(
                        GoldSessionSnapshotRecord.instrument_id == self._instrument_id,
                        GoldSessionSnapshotRecord.venue_date == session_state.venue_date,
                        GoldSessionSnapshotRecord.session == session_state.session.value,
                        GoldSessionSnapshotRecord.engine_version
                        == GOLD_INTELLIGENCE_ENGINE_VERSION,
                    )
                )
                session_payload = session_state.model_dump(mode="json")
                if session_record is None:
                    session.add(
                        GoldSessionSnapshotRecord(
                            instrument_id=self._instrument_id,
                            venue_date=session_state.venue_date,
                            session=session_state.session.value,
                            starts_at=session_state.starts_at,
                            ends_at=session_state.ends_at,
                            status=session_state.status.value,
                            engine_version=GOLD_INTELLIGENCE_ENGINE_VERSION,
                            snapshot=session_payload,
                        )
                    )
                else:
                    session_record.starts_at = session_state.starts_at
                    session_record.ends_at = session_state.ends_at
                    session_record.status = session_state.status.value
                    session_record.snapshot = session_payload
            await session.commit()

    async def _candles(self, session: AsyncSession, as_of: datetime) -> list[NormalizedCandle]:
        if self._instrument_id is None:
            return []
        records = list(
            (
                await session.scalars(
                    select(Candle)
                    .where(
                        Candle.instrument_id == self._instrument_id,
                        Candle.timeframe == Timeframe.M5.value,
                        Candle.timestamp >= as_of - timedelta(hours=36),
                        Candle.timestamp <= as_of,
                    )
                    .order_by(Candle.timestamp)
                )
            ).all()
        )
        return [self._normalized_candle(record) for record in records]

    async def _quote(self, session: AsyncSession, as_of: datetime) -> NormalizedQuote | None:
        if self._instrument_id is None:
            return None
        record = await session.scalar(
            select(Quote)
            .where(
                Quote.instrument_id == self._instrument_id,
                Quote.source_timestamp <= as_of,
            )
            .order_by(Quote.source_timestamp.desc())
            .limit(1)
        )
        return self._normalized_quote(record) if record else None

    async def _price_change(
        self, session: AsyncSession, as_of: datetime, quote: NormalizedQuote | None
    ) -> tuple[Decimal | None, Decimal | None]:
        if self._instrument_id is None or quote is None:
            return None, None
        previous = await session.scalar(
            select(Candle)
            .where(
                Candle.instrument_id == self._instrument_id,
                Candle.timeframe == Timeframe.D1.value,
                Candle.timestamp < as_of,
            )
            .order_by(Candle.timestamp.desc())
            .limit(1)
        )
        if previous is None or as_of - _utc(previous.timestamp) > timedelta(days=2):
            return None, None
        baseline = Decimal(previous.close)
        change = Decimal(quote.value) - baseline
        return change, (change / baseline * Decimal(100)) if baseline else None

    @staticmethod
    def _normalized_quote(record: Quote) -> NormalizedQuote:
        return NormalizedQuote(
            instrument="XAUUSD",
            value=Decimal(record.value),
            source=record.source,
            source_timestamp=_utc(record.source_timestamp),
            received_at=_utc(record.received_at),
            latency_ms=record.latency_ms,
            freshness=record.freshness,
            quality=record.quality,
            data_mode=record.data_mode,
        )

    @staticmethod
    def _normalized_candle(record: Candle) -> NormalizedCandle:
        return NormalizedCandle(
            instrument="XAUUSD",
            timeframe=Timeframe(record.timeframe),
            timestamp=_utc(record.timestamp),
            open=Decimal(record.open),
            high=Decimal(record.high),
            low=Decimal(record.low),
            close=Decimal(record.close),
            volume=Decimal(record.volume) if record.volume is not None else None,
            source=record.source,
            received_at=_utc(record.received_at),
            latency_ms=record.latency_ms,
            freshness=record.freshness,
            quality=record.quality,
            data_mode=record.data_mode,
        )
