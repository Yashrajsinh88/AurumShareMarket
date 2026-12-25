from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import mean
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.engines.gold import GOLD_INTELLIGENCE_ENGINE_VERSION
from app.engines.gold.schemas import Availability
from app.engines.india import INDIA_INTELLIGENCE_ENGINE_VERSION
from app.engines.india.schemas import BreadthLabel, RelativeStrengthLabel
from app.engines.market_structure import MARKET_STRUCTURE_ENGINE_VERSION
from app.engines.market_structure.schemas import BreakoutEvent, LiquidityEvent, StructureEvent
from app.engines.news import NEWS_INTELLIGENCE_ENGINE_VERSION
from app.engines.news.schemas import NewsMateriality, NewsSentiment
from app.engines.why_moved import WHY_MOVED_ENGINE_VERSION, build_attribution
from app.engines.why_moved.schemas import (
    AttributionCapability,
    AttributionEvidenceCandidate,
    AttributionPriceMove,
    AttributionTimelineEvent,
    AttributionWindow,
    EvidenceDirection,
    EvidenceRole,
    EvidenceType,
    MoveDirection,
    WhyMovedAttribution,
    WhyMovedInstrument,
    WhyMovedInstrumentCatalog,
)
from app.engines.why_moved.signals import alignment, technical_evidence, volume_evidence
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.why_moved import WhyMovedSnapshotRecord
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.news import NewsIntelligenceService
from app.services.structure import StructureService

logger = structlog.get_logger(__name__)

SUPPORTED_PROFILES = frozenset({"GOLD", "INDIA_INDEX", "INDIA_EQUITY"})


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _capability(
    name: str,
    weight: int,
    availability: Availability,
    *,
    source: str | None = None,
    freshness: Freshness = Freshness.UNAVAILABLE,
    quality: DataQuality = DataQuality.UNAVAILABLE,
    reason: str | None = None,
) -> AttributionCapability:
    return AttributionCapability(
        capability=name,
        availability=availability,
        weight=weight,
        source=source,
        freshness=freshness,
        quality=quality,
        reason=reason,
    )


class WhyMovedService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        structure: StructureService,
        gold: GoldIntelligenceService,
        india: IndiaIntelligenceService,
        news: NewsIntelligenceService,
        *,
        primary_threshold: int = 70,
        high_confidence_threshold: int = 80,
        medium_confidence_threshold: int = 60,
        volume_expansion_ratio: Decimal = Decimal("1.20"),
        maximum_timeline_events: int = 100,
    ) -> None:
        self._session_factory = session_factory
        self._structure = structure
        self._gold = gold
        self._india = india
        self._news = news
        self._primary_threshold = primary_threshold
        self._high_confidence_threshold = high_confidence_threshold
        self._medium_confidence_threshold = medium_confidence_threshold
        self._volume_expansion_ratio = volume_expansion_ratio
        self._maximum_timeline_events = maximum_timeline_events
        self._instruments: dict[str, Instrument] = {}

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            instruments = list(
                (
                    await session.scalars(
                        select(Instrument)
                        .options(selectinload(Instrument.metadata_record))
                        .where(Instrument.enabled.is_(True))
                    )
                ).all()
            )
        self._instruments = {
            item.symbol: item
            for item in instruments
            if item.analysis_profile in SUPPORTED_PROFILES
            and item.symbol not in {"NIFTYIT", "NIFTYAUTO", "NIFTYPHARMA", "NIFTYMETAL"}
        }
        await logger.ainfo(
            "why_moved_initialized",
            engine_version=WHY_MOVED_ENGINE_VERSION,
            instruments=len(self._instruments),
        )

    def catalog(self) -> WhyMovedInstrumentCatalog:
        if not self._instruments:
            raise RuntimeError("Why-moved service is not initialized")
        priority = {"XAUUSD": 0, "NIFTY": 1, "BANKNIFTY": 2}
        instruments = sorted(
            self._instruments.values(),
            key=lambda item: (priority.get(item.symbol, 3), item.symbol),
        )
        return WhyMovedInstrumentCatalog(
            as_of=datetime.now(UTC),
            engine_version=WHY_MOVED_ENGINE_VERSION,
            instruments=[
                WhyMovedInstrument(
                    symbol=item.symbol,
                    display_name=item.display_name,
                    market=item.market,
                    asset_class=item.asset_class,
                    timezone=item.timezone,
                )
                for item in instruments
            ],
        )

    async def analyze(
        self,
        symbol: str,
        window: AttributionWindow,
        *,
        as_of: datetime | None = None,
    ) -> WhyMovedAttribution:
        normalized = symbol.strip().upper()
        instrument = self._instruments.get(normalized)
        if instrument is None:
            raise KeyError(normalized)
        price_move, price_limitations = await self._price_move(instrument, window, as_of)
        evidence: list[AttributionEvidenceCandidate] = []
        timeline: list[AttributionTimelineEvent] = []
        capabilities: list[AttributionCapability] = []
        limitations = list(price_limitations)

        capabilities.append(
            _capability(
                "PRICE_MOVEMENT",
                15,
                Availability.AVAILABLE,
                source=price_move.source,
                freshness=price_move.freshness,
                quality=price_move.quality,
            )
        )
        volume_signal = volume_evidence(price_move, self._volume_expansion_ratio)
        if volume_signal is not None:
            evidence.append(volume_signal)
        capabilities.append(
            _capability(
                "TRADED_VOLUME",
                10,
                Availability.AVAILABLE
                if price_move.volume_ratio is not None
                else Availability.PARTIAL,
                source=price_move.source,
                freshness=price_move.freshness,
                quality=price_move.quality,
                reason=(
                    None
                    if price_move.volume_ratio is not None
                    else "A preceding volume baseline is unavailable for this window."
                ),
            )
        )

        technical, technical_timeline, technical_capabilities = self._technical_context(
            normalized, price_move
        )
        evidence.extend(technical)
        timeline.extend(technical_timeline)
        capabilities.extend(technical_capabilities)

        news_evidence, news_timeline, news_capability = await self._news_context(
            normalized, price_move
        )
        evidence.extend(news_evidence)
        timeline.extend(news_timeline)
        capabilities.append(news_capability)

        if instrument.analysis_profile == "GOLD":
            domain_evidence, domain_timeline, domain_capabilities, domain_limitations = (
                self._gold_context(price_move)
            )
            input_versions = {
                "market_structure": MARKET_STRUCTURE_ENGINE_VERSION,
                "gold": GOLD_INTELLIGENCE_ENGINE_VERSION,
                "news": NEWS_INTELLIGENCE_ENGINE_VERSION,
            }
        else:
            domain_evidence, domain_timeline, domain_capabilities, domain_limitations = (
                self._india_context(instrument, price_move)
            )
            input_versions = {
                "market_structure": MARKET_STRUCTURE_ENGINE_VERSION,
                "india": INDIA_INTELLIGENCE_ENGINE_VERSION,
                "news": NEWS_INTELLIGENCE_ENGINE_VERSION,
            }
        evidence.extend(domain_evidence)
        timeline.extend(domain_timeline)
        capabilities.extend(domain_capabilities)
        limitations.extend(domain_limitations)

        attribution = build_attribution(
            symbol=normalized,
            display_name=instrument.display_name,
            window=window,
            price_move=price_move,
            evidence=evidence,
            timeline=timeline[-self._maximum_timeline_events :],
            capabilities=capabilities,
            limitations=limitations,
            input_versions=input_versions,
            primary_threshold=self._primary_threshold,
            high_confidence_threshold=self._high_confidence_threshold,
            medium_confidence_threshold=self._medium_confidence_threshold,
        )
        await self._persist(instrument.id, attribution)
        return attribution

    async def _price_move(
        self,
        instrument: Instrument,
        window: AttributionWindow,
        as_of: datetime | None,
    ) -> tuple[AttributionPriceMove, list[str]]:
        normalized_as_of = _utc(as_of) if as_of is not None else None
        async with self._session_factory() as session:
            latest_statement = select(Candle).where(
                Candle.instrument_id == instrument.id,
                Candle.timeframe == Timeframe.M5.value,
                Candle.quality.notin_([DataQuality.INVALID.value, DataQuality.UNAVAILABLE.value]),
            )
            if normalized_as_of is not None:
                latest_statement = latest_statement.where(Candle.timestamp <= normalized_as_of)
            latest = await session.scalar(
                latest_statement.order_by(desc(Candle.timestamp)).limit(1)
            )
            if latest is None:
                raise LookupError(
                    f"Validated 5-minute candles are unavailable for {instrument.symbol}"
                )
            end_at = _utc(latest.timestamp)
            requested_start = self._window_start(end_at, window, instrument.timezone)
            records = list(
                (
                    await session.scalars(
                        select(Candle)
                        .where(
                            Candle.instrument_id == instrument.id,
                            Candle.timeframe == Timeframe.M5.value,
                            Candle.timestamp >= requested_start,
                            Candle.timestamp <= end_at,
                            Candle.quality.notin_(
                                [DataQuality.INVALID.value, DataQuality.UNAVAILABLE.value]
                            ),
                        )
                        .order_by(Candle.timestamp)
                    )
                ).all()
            )
            if not records:
                raise LookupError(
                    f"The selected window has no validated candles for {instrument.symbol}"
                )
            prior = list(
                (
                    await session.scalars(
                        select(Candle)
                        .where(
                            Candle.instrument_id == instrument.id,
                            Candle.timeframe == Timeframe.M5.value,
                            Candle.timestamp < records[0].timestamp,
                            Candle.quality.notin_(
                                [DataQuality.INVALID.value, DataQuality.UNAVAILABLE.value]
                            ),
                        )
                        .order_by(desc(Candle.timestamp))
                        .limit(len(records))
                    )
                ).all()
            )
        start_price = Decimal(records[0].open)
        end_price = Decimal(records[-1].close)
        absolute_change = end_price - start_price
        percent_change = absolute_change / start_price * Decimal(100)
        direction = (
            MoveDirection.UP
            if absolute_change > 0
            else MoveDirection.DOWN
            if absolute_change < 0
            else MoveDirection.FLAT
        )
        current_volumes = [Decimal(item.volume) for item in records if item.volume is not None]
        prior_volumes = [Decimal(item.volume) for item in prior if item.volume is not None]
        baseline_volume = mean(prior_volumes) if prior_volumes else Decimal(0)
        volume_ratio = (
            mean(current_volumes) / baseline_volume
            if current_volumes
            and len(current_volumes) == len(records)
            and len(prior_volumes) == len(prior)
            and baseline_volume > 0
            else None
        )
        freshness = self._worst_freshness([Freshness(item.freshness) for item in records])
        quality = self._worst_quality([DataQuality(item.quality) for item in records])
        sources = sorted({item.source for item in records})
        actual_start = _utc(records[0].timestamp)
        limitations = []
        if volume_ratio is None:
            limitations.append("Volume comparison is unavailable: missing data or a zero baseline.")
        if actual_start > requested_start + timedelta(minutes=5):
            limitations.append(
                f"The {window.value} request is partially covered; validated candles begin at "
                f"{actual_start.isoformat()}."
            )
        return (
            AttributionPriceMove(
                start_at=actual_start,
                end_at=end_at,
                start_price=start_price,
                end_price=end_price,
                absolute_change=absolute_change,
                percent_change=percent_change,
                direction=direction,
                high=max(Decimal(item.high) for item in records),
                low=min(Decimal(item.low) for item in records),
                candle_count=len(records),
                volume_ratio=volume_ratio,
                timeframe=Timeframe.M5,
                source=sources[0] if len(sources) == 1 else "MULTIPLE_VALIDATED_SOURCES",
                freshness=freshness,
                quality=quality,
            ),
            limitations,
        )

    @staticmethod
    def _window_start(end_at: datetime, window: AttributionWindow, timezone: str) -> datetime:
        if window is AttributionWindow.M15:
            return end_at - timedelta(minutes=15)
        if window is AttributionWindow.H1:
            return end_at - timedelta(hours=1)
        local_end = end_at.astimezone(ZoneInfo(timezone))
        if window is AttributionWindow.TODAY:
            local_start = local_end.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            local_start = (local_end - timedelta(days=local_end.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
        return local_start.astimezone(UTC)

    def _technical_context(
        self, symbol: str, price_move: AttributionPriceMove
    ) -> tuple[
        list[AttributionEvidenceCandidate],
        list[AttributionTimelineEvent],
        list[AttributionCapability],
    ]:
        try:
            raw_structure_events = [
                item
                for item in self._structure.structure_events(symbol, None, 500)
                if price_move.start_at <= item.confirmed_at <= price_move.end_at
            ]
            raw_liquidity_events = [
                item
                for item in self._structure.liquidity_events(symbol, None, 500)
                if price_move.start_at <= item.confirmed_at <= price_move.end_at
            ]
            raw_breakout_events = [
                item
                for item in self._structure.breakout_events(symbol, None, 500)
                if price_move.start_at <= item.confirmed_at <= price_move.end_at
            ]
            structure_by_key: dict[tuple[str, str, datetime], StructureEvent] = {}
            for structure_item in raw_structure_events:
                structure_key = (
                    structure_item.event_type.value,
                    structure_item.timeframe.value,
                    structure_item.confirmed_at,
                )
                previous_structure = structure_by_key.get(structure_key)
                if (
                    previous_structure is None
                    or structure_item.quality > previous_structure.quality
                ):
                    structure_by_key[structure_key] = structure_item
            liquidity_by_key: dict[tuple[str, str, str, datetime], LiquidityEvent] = {}
            for liquidity_item in raw_liquidity_events:
                liquidity_key = (
                    liquidity_item.event_type.value,
                    liquidity_item.level_type.value,
                    liquidity_item.timeframe.value,
                    liquidity_item.confirmed_at,
                )
                previous_liquidity = liquidity_by_key.get(liquidity_key)
                if (
                    previous_liquidity is None
                    or liquidity_item.strength > previous_liquidity.strength
                ):
                    liquidity_by_key[liquidity_key] = liquidity_item
            breakout_by_key: dict[tuple[str, str, datetime], BreakoutEvent] = {}
            for breakout_item in raw_breakout_events:
                breakout_key = (
                    breakout_item.state.value,
                    breakout_item.timeframe.value,
                    breakout_item.confirmed_at,
                )
                previous_breakout = breakout_by_key.get(breakout_key)
                if previous_breakout is None or breakout_item.quality > previous_breakout.quality:
                    breakout_by_key[breakout_key] = breakout_item
            evidence, timeline = technical_evidence(
                price_move,
                list(structure_by_key.values()),
                list(liquidity_by_key.values()),
                list(breakout_by_key.values()),
            )
            multi = self._structure.multi_timeframe(symbol)
            structure_direction = (
                MoveDirection.UP
                if "BULLISH" in multi.alignment or "BULLISH" in multi.higher_timeframe
                else MoveDirection.DOWN
                if "BEARISH" in multi.alignment or "BEARISH" in multi.higher_timeframe
                else MoveDirection.FLAT
            )
            if structure_direction is not MoveDirection.FLAT:
                evidence.append(
                    AttributionEvidenceCandidate(
                        id=f"regime:{symbol}:{multi.as_of.isoformat()}",
                        evidence_type=EvidenceType.REGIME,
                        role=EvidenceRole.TECHNICAL,
                        title=f"{multi.alignment.replace('_', ' ').title()} structure backdrop",
                        detail=multi.summary,
                        direction=alignment(structure_direction, price_move.direction),
                        score=58,
                        observed_at=multi.as_of,
                        source="multi_timeframe_structure_engine",
                        quality=multi.data_quality,
                        values={
                            "higher_timeframe": multi.higher_timeframe,
                            "intraday": multi.intraday,
                            "alignment": multi.alignment,
                        },
                        rationale_codes=["END_OF_WINDOW_STRUCTURE_CONTEXT"],
                    )
                )
            capabilities = [
                _capability(
                    "MARKET_STRUCTURE",
                    15,
                    Availability.AVAILABLE,
                    source="market_structure_engine",
                    freshness=multi.freshness,
                    quality=multi.data_quality,
                ),
                _capability(
                    "LIQUIDITY_EVENTS",
                    10,
                    Availability.AVAILABLE,
                    source="liquidity_engine",
                    freshness=multi.freshness,
                    quality=multi.data_quality,
                ),
            ]
            return evidence, timeline, capabilities
        except KeyError:
            reason = "Deterministic structure state is unavailable for this instrument."
            return (
                [],
                [],
                [
                    _capability("MARKET_STRUCTURE", 15, Availability.UNAVAILABLE, reason=reason),
                    _capability("LIQUIDITY_EVENTS", 10, Availability.UNAVAILABLE, reason=reason),
                ],
            )

    async def _news_context(
        self, symbol: str, price_move: AttributionPriceMove
    ) -> tuple[
        list[AttributionEvidenceCandidate],
        list[AttributionTimelineEvent],
        AttributionCapability,
    ]:
        feed = await self._news.feed(as_of=price_move.end_at, assets=[symbol], limit=100)
        evidence: list[AttributionEvidenceCandidate] = []
        timeline: list[AttributionTimelineEvent] = []
        for article in feed.articles:
            known_at = max(article.published_at, article.received_at)
            if known_at < price_move.start_at:
                continue
            article_direction = (
                MoveDirection.UP
                if article.sentiment is NewsSentiment.POSITIVE
                else MoveDirection.DOWN
                if article.sentiment is NewsSentiment.NEGATIVE
                else MoveDirection.FLAT
            )
            direction = alignment(article_direction, price_move.direction)
            score = min(
                95, article.current_importance + (10 if article.market_reaction_confirmed else 0)
            )
            detail = (
                f"{article.source} published a {article.materiality.value.lower()}-materiality "
                f"{article.category.value.lower().replace('_', ' ')} item. Temporal alignment "
                "does not prove causality."
            )
            candidate_id = f"news:{article.id}"
            if direction is not EvidenceDirection.NEUTRAL:
                evidence.append(
                    AttributionEvidenceCandidate(
                        id=candidate_id,
                        evidence_type=EvidenceType.NEWS,
                        role=(
                            EvidenceRole.DRIVER
                            if article.materiality is NewsMateriality.HIGH
                            else EvidenceRole.SUPPORTING
                        ),
                        title=article.title,
                        detail=detail,
                        direction=direction,
                        score=score,
                        observed_at=known_at,
                        source=article.source,
                        source_reference=article.source_reference,
                        quality=article.quality,
                        values={
                            "materiality": article.materiality.value,
                            "importance": article.current_importance,
                            "reaction_confirmed": article.market_reaction_confirmed,
                        },
                        rationale_codes=["TIME_BOUNDED_NEWS", "TEMPORAL_ASSOCIATION_ONLY"],
                    )
                )
            timeline.append(
                AttributionTimelineEvent(
                    id=f"timeline:{candidate_id}",
                    occurred_at=known_at,
                    event_type=EvidenceType.NEWS,
                    title=article.title,
                    detail=detail,
                    source=article.source,
                    evidence_id=candidate_id
                    if direction is not EvidenceDirection.NEUTRAL
                    else None,
                    importance=article.current_importance,
                    quality=article.quality,
                )
            )
        capability = _capability(
            "AUTHORIZED_NEWS",
            15,
            feed.capability.availability,
            source=feed.capability.provider,
            freshness=feed.capability.freshness,
            quality=feed.capability.quality,
            reason=feed.capability.reason,
        )
        return evidence, timeline, capability

    def _gold_context(
        self, price_move: AttributionPriceMove
    ) -> tuple[
        list[AttributionEvidenceCandidate],
        list[AttributionTimelineEvent],
        list[AttributionCapability],
        list[str],
    ]:
        state = self._gold.state()
        evidence: list[AttributionEvidenceCandidate] = []
        timeline: list[AttributionTimelineEvent] = []
        for component in state.macro.components:
            if (
                not component.available
                or component.change is None
                or component.observed_at is None
                or component.observed_at > price_move.end_at
            ):
                continue
            inverse = any(
                token in component.code.upper()
                for token in ("DXY", "USD", "YIELD", "US2Y", "US10Y", "REAL_YIELD")
            )
            component_direction = (
                (MoveDirection.DOWN if component.change > 0 else MoveDirection.UP)
                if inverse
                else (MoveDirection.UP if component.change > 0 else MoveDirection.DOWN)
            )
            candidate_id = f"macro:{component.code}:{component.observed_at.isoformat()}"
            detail = (
                f"{component.label} changed by {component.change} {component.unit or ''}. "
                "The configured Gold relationship is directional context, not proof of cause."
            )
            evidence.append(
                AttributionEvidenceCandidate(
                    id=candidate_id,
                    evidence_type=EvidenceType.MACRO,
                    role=EvidenceRole.DRIVER,
                    title=f"{component.label} change",
                    detail=detail,
                    direction=alignment(component_direction, price_move.direction),
                    score=78,
                    observed_at=component.observed_at,
                    source=component.source or "gold_macro_adapter",
                    quality=component.quality,
                    values={"change": str(component.change), "unit": component.unit},
                    rationale_codes=["AUTHORIZED_MACRO_OBSERVATION", "DIRECTIONAL_RELATIONSHIP"],
                )
            )
            timeline.append(
                AttributionTimelineEvent(
                    id=f"timeline:{candidate_id}",
                    occurred_at=component.observed_at,
                    event_type=EvidenceType.MACRO,
                    title=f"{component.label} observation",
                    detail=detail,
                    source=component.source or "gold_macro_adapter",
                    evidence_id=candidate_id,
                    importance=78,
                    quality=component.quality,
                )
            )
        for event in state.economic_events.events:
            if price_move.start_at <= event.scheduled_at <= price_move.end_at:
                timeline.append(
                    AttributionTimelineEvent(
                        id=f"economic-event:{event.id}",
                        occurred_at=event.scheduled_at,
                        event_type=EvidenceType.MACRO,
                        title=event.name,
                        detail=(
                            "Economic event timing is shown without inferring direction when a "
                            "validated surprise calculation is unavailable."
                        ),
                        source=event.source,
                        importance={"LOW": 35, "MEDIUM": 60, "HIGH": 85}[event.importance.value],
                        quality=event.quality,
                    )
                )
        capabilities = [
            _capability(
                "GOLD_MACRO",
                20,
                state.macro.availability,
                source=next((item.source for item in state.macro.components if item.source), None),
                freshness=next(
                    (item.freshness for item in state.macro.components if item.available),
                    Freshness.UNAVAILABLE,
                ),
                quality=next(
                    (item.quality for item in state.macro.components if item.available),
                    DataQuality.UNAVAILABLE,
                ),
                reason=state.macro.limitations[0] if state.macro.limitations else None,
            ),
            _capability(
                "COMEX_FUTURES_FLOW",
                15,
                state.comex_exchange_liquidity.availability,
                source=state.comex_exchange_liquidity.source,
                freshness=state.comex_exchange_liquidity.freshness,
                quality=state.comex_exchange_liquidity.quality,
                reason=state.comex_exchange_liquidity.reason,
            ),
        ]
        return evidence, timeline, capabilities, state.limitations

    def _india_context(
        self, instrument: Instrument, price_move: AttributionPriceMove
    ) -> tuple[
        list[AttributionEvidenceCandidate],
        list[AttributionTimelineEvent],
        list[AttributionCapability],
        list[str],
    ]:
        state = self._india.state()
        evidence: list[AttributionEvidenceCandidate] = []
        timeline: list[AttributionTimelineEvent] = []
        breadth = state.breadth
        breadth_direction = (
            MoveDirection.UP
            if breadth.label in {BreadthLabel.STRONG, BreadthLabel.POSITIVE}
            else MoveDirection.DOWN
            if breadth.label in {BreadthLabel.WEAK, BreadthLabel.VERY_WEAK}
            else MoveDirection.FLAT
        )
        if breadth_direction is not MoveDirection.FLAT:
            evidence.append(
                AttributionEvidenceCandidate(
                    id=f"breadth:{breadth.as_of.isoformat()}",
                    evidence_type=EvidenceType.MARKET_BREADTH,
                    role=EvidenceRole.SUPPORTING,
                    title=f"{breadth.label.value.replace('_', ' ').title()} market breadth",
                    detail=(
                        f"The observed universe had {breadth.advancers} advancers and "
                        f"{breadth.decliners} decliners at {breadth.coverage_percent}% coverage."
                    ),
                    direction=alignment(breadth_direction, price_move.direction),
                    score=72 if breadth.availability is Availability.AVAILABLE else 58,
                    observed_at=breadth.as_of,
                    source="india_breadth_engine",
                    quality=breadth.quality,
                    values={
                        "label": breadth.label.value,
                        "coverage_percent": str(breadth.coverage_percent),
                        "advancers": breadth.advancers,
                        "decliners": breadth.decliners,
                    },
                    rationale_codes=["OBSERVED_UNIVERSE_ONLY"],
                    limitations=[breadth.reason] if breadth.reason else [],
                )
            )
        capabilities = [
            _capability(
                "MARKET_BREADTH",
                10 if instrument.analysis_profile == "INDIA_EQUITY" else 15,
                breadth.availability,
                source="india_breadth_engine",
                freshness=breadth.freshness,
                quality=breadth.quality,
                reason=breadth.reason,
            )
        ]
        attributes = instrument.metadata_record.attributes if instrument.metadata_record else {}
        sector = str(attributes.get("sector") or "")
        sector_state = next(
            (item for item in state.sector_rotation.rankings if item.sector == sector), None
        )
        if instrument.symbol == "NIFTY":
            usable_returns = [
                item.return_1d
                for item in state.sector_rotation.rankings
                if item.return_1d is not None
            ]
            positive = sum(value > 0 for value in usable_returns)
            negative = sum(value < 0 for value in usable_returns)
            sector_direction = (
                MoveDirection.UP
                if positive > negative
                else MoveDirection.DOWN
                if negative > positive
                else MoveDirection.FLAT
            )
            if sector_direction is not MoveDirection.FLAT:
                evidence.append(
                    AttributionEvidenceCandidate(
                        id=f"sector-participation:{state.sector_rotation.as_of.isoformat()}",
                        evidence_type=EvidenceType.SECTOR_ROTATION,
                        role=EvidenceRole.SUPPORTING,
                        title="Cross-sector participation",
                        detail=(
                            f"{positive} observed sectors were positive and {negative} were "
                            "negative in the latest daily comparison."
                        ),
                        direction=alignment(sector_direction, price_move.direction),
                        score=65,
                        observed_at=state.sector_rotation.as_of,
                        source="india_sector_rotation_engine",
                        quality=state.quality,
                        values={"positive_sectors": positive, "negative_sectors": negative},
                        rationale_codes=["OBSERVED_SECTOR_SET"],
                    )
                )
        elif sector_state is not None and sector_state.return_1d is not None:
            sector_direction = (
                MoveDirection.UP if sector_state.return_1d > 0 else MoveDirection.DOWN
            )
            evidence.append(
                AttributionEvidenceCandidate(
                    id=f"sector:{sector_state.sector}:{state.sector_rotation.as_of.isoformat()}",
                    evidence_type=EvidenceType.SECTOR_ROTATION,
                    role=EvidenceRole.SUPPORTING,
                    title=f"{sector_state.sector.title()} sector move",
                    detail=(
                        f"The configured sector returned {sector_state.return_1d}% and ranked "
                        f"{sector_state.rank} of {state.sector_rotation.ranked_sectors}."
                    ),
                    direction=alignment(sector_direction, price_move.direction),
                    score=sector_state.score,
                    observed_at=state.sector_rotation.as_of,
                    source="india_sector_rotation_engine",
                    quality=sector_state.quality,
                    values={
                        "sector": sector_state.sector,
                        "return_1d": str(sector_state.return_1d),
                        "rank": sector_state.rank,
                    },
                    rationale_codes=["SECTOR_RELATIVE_CONTEXT", "SCORE_NOT_PROBABILITY"],
                )
            )
        capabilities.append(
            _capability(
                "SECTOR_ROTATION",
                5 if instrument.analysis_profile == "INDIA_EQUITY" else 10,
                state.sector_rotation.availability,
                source="india_sector_rotation_engine",
                freshness=state.freshness,
                quality=state.quality,
                reason=state.sector_rotation.reason,
            )
        )

        if instrument.analysis_profile == "INDIA_EQUITY":
            try:
                relative = self._india.relative_strength(instrument.symbol)
            except KeyError:
                relative = None
            if relative is not None and relative.score is not None:
                relative_direction = (
                    MoveDirection.UP
                    if relative.versus_market is RelativeStrengthLabel.STRONG
                    else MoveDirection.DOWN
                    if relative.versus_market is RelativeStrengthLabel.WEAK
                    else MoveDirection.FLAT
                )
                if relative_direction is not MoveDirection.FLAT:
                    evidence.append(
                        AttributionEvidenceCandidate(
                            id=f"relative-strength:{relative.symbol}:{relative.as_of.isoformat()}",
                            evidence_type=EvidenceType.RELATIVE_STRENGTH,
                            role=EvidenceRole.SUPPORTING,
                            title=f"{relative.versus_market.value.title()} relative strength",
                            detail=(
                                f"{relative.symbol} is {relative.versus_market.value.lower()} "
                                f"versus {relative.benchmark_symbol} and "
                                f"{relative.versus_sector.value.lower()} versus its sector."
                            ),
                            direction=alignment(relative_direction, price_move.direction),
                            score=relative.score,
                            observed_at=relative.as_of,
                            source="india_relative_strength_engine",
                            quality=relative.quality,
                            values={
                                "score": relative.score,
                                "versus_market": relative.versus_market.value,
                                "versus_sector": relative.versus_sector.value,
                            },
                            rationale_codes=["RELATIVE_NOT_ABSOLUTE_PERFORMANCE"],
                        )
                    )
            capabilities.append(
                _capability(
                    "RELATIVE_STRENGTH",
                    10,
                    relative.availability if relative is not None else Availability.UNAVAILABLE,
                    source="india_relative_strength_engine" if relative is not None else None,
                    freshness=relative.freshness if relative is not None else Freshness.UNAVAILABLE,
                    quality=relative.quality if relative is not None else DataQuality.UNAVAILABLE,
                    reason=relative.reason
                    if relative is not None
                    else "Relative strength unavailable.",
                )
            )
            corporate = state.corporate_events
            for event in corporate.events:
                if (
                    event.symbol == instrument.symbol
                    and price_move.start_at <= event.published_at <= price_move.end_at
                ):
                    timeline.append(
                        AttributionTimelineEvent(
                            id=f"corporate:{event.id}",
                            occurred_at=event.published_at,
                            event_type=EvidenceType.CORPORATE_EVENT,
                            title=event.title,
                            detail=(
                                "Official announcement timing is shown without inferring a "
                                "directional impact that the source did not provide."
                            ),
                            source=event.source,
                            importance={"LOW": 35, "MEDIUM": 60, "HIGH": 85, "UNKNOWN": 30}[
                                event.materiality.value
                            ],
                            quality=event.quality,
                        )
                    )
            capabilities.append(
                _capability(
                    "CORPORATE_ANNOUNCEMENTS",
                    10,
                    corporate.availability,
                    source=corporate.source,
                    freshness=(
                        state.freshness
                        if corporate.availability is not Availability.UNAVAILABLE
                        else Freshness.UNAVAILABLE
                    ),
                    quality=(
                        state.quality
                        if corporate.availability is not Availability.UNAVAILABLE
                        else DataQuality.UNAVAILABLE
                    ),
                    reason=corporate.reason,
                )
            )
        else:
            capabilities.append(
                _capability(
                    "FII_DII_FLOW",
                    10,
                    state.fii_dii.availability,
                    source=state.fii_dii.source,
                    freshness=state.fii_dii.freshness,
                    quality=state.fii_dii.quality,
                    reason=state.fii_dii.reason,
                )
            )
        return evidence, timeline, capabilities, state.limitations

    async def _persist(self, instrument_id: UUID, attribution: WhyMovedAttribution) -> None:
        async with self._session_factory() as session:
            record = await session.scalar(
                select(WhyMovedSnapshotRecord).where(
                    WhyMovedSnapshotRecord.instrument_id == instrument_id,
                    WhyMovedSnapshotRecord.window == attribution.window.value,
                    WhyMovedSnapshotRecord.as_of == attribution.as_of,
                    WhyMovedSnapshotRecord.engine_version == WHY_MOVED_ENGINE_VERSION,
                )
            )
            payload = attribution.model_dump(mode="json")
            if record is None:
                record = WhyMovedSnapshotRecord(
                    instrument_id=instrument_id,
                    window=attribution.window.value,
                    window_start=attribution.window_start,
                    as_of=attribution.as_of,
                    availability=attribution.availability.value,
                    evidence_quality=attribution.evidence_quality.value,
                    attribution_confidence=attribution.attribution_confidence,
                    evidence_completeness=attribution.evidence_completeness,
                    engine_version=WHY_MOVED_ENGINE_VERSION,
                    snapshot=payload,
                )
                session.add(record)
            else:
                record.window_start = attribution.window_start
                record.availability = attribution.availability.value
                record.evidence_quality = attribution.evidence_quality.value
                record.attribution_confidence = attribution.attribution_confidence
                record.evidence_completeness = attribution.evidence_completeness
                record.snapshot = payload
            await session.commit()

    @staticmethod
    def _worst_freshness(values: list[Freshness]) -> Freshness:
        order = {
            Freshness.LIVE: 0,
            Freshness.DELAYED: 1,
            Freshness.EOD: 2,
            Freshness.HISTORICAL: 3,
            Freshness.STALE: 4,
            Freshness.UNAVAILABLE: 5,
        }
        return max(values, key=order.__getitem__)

    @staticmethod
    def _worst_quality(values: list[DataQuality]) -> DataQuality:
        order = {
            DataQuality.VALID: 0,
            DataQuality.SUSPECT: 1,
            DataQuality.INVALID: 2,
            DataQuality.UNAVAILABLE: 3,
        }
        return max(values, key=order.__getitem__)
