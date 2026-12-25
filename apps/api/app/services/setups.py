from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import structlog
from sqlalchemy import desc, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.gold.schemas import (
    Availability,
    EventModeStatus,
    SessionStatus,
)
from app.engines.india import INDIA_INTELLIGENCE_ENGINE_VERSION
from app.engines.market_structure.version import MARKET_STRUCTURE_ENGINE_VERSION
from app.engines.news import NEWS_INTELLIGENCE_ENGINE_VERSION
from app.engines.news.schemas import NewsArticle, NewsMateriality
from app.engines.setups.schemas import (
    SetupAssessmentInput,
    SetupCandidate,
    SetupComponentKey,
    SetupDirection,
    SetupEvidence,
    SetupHistory,
    SetupMarket,
    SetupScanFeed,
    SetupScanSummary,
    SetupScoringProfile,
    SetupStatus,
    SetupType,
)
from app.engines.setups.scoring import score_setup
from app.engines.setups.signals import (
    breadth_evidence,
    breakout_evidence,
    contextual_evidence,
    direction_from_state,
    liquidity_and_location_evidence,
    relative_evidence,
    structure_evidence,
    volume_evidence,
)
from app.engines.setups.version import SETUP_SCANNER_ENGINE_VERSION
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.setup import SetupCandidateRecord, SetupSnapshotRecord
from app.schemas.alerts import AlertEvent, AlertSeverity, AlertSourceType
from app.schemas.common import DataQuality, Timeframe
from app.schemas.market_data import NormalizedCandle
from app.services.alerts import AlertCenterService
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.news import NewsIntelligenceService
from app.services.structure import StructureService
from app.websocket.hub import WebSocketHub

logger = structlog.get_logger(__name__)

type TransportUpdate = tuple[str, dict[str, object]]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _news_evidence(
    feed_availability: Availability,
    articles: list[NewsArticle],
    direction: SetupDirection,
    key: SetupComponentKey,
    unavailable_reason: str | None,
) -> tuple[SetupEvidence, bool, list[str]]:
    if feed_availability is Availability.UNAVAILABLE:
        reason = unavailable_reason or "An authorized news source is unavailable."
        return (
            SetupEvidence(
                key=key,
                availability=Availability.UNAVAILABLE,
                rationale_codes=["NEWS_UNAVAILABLE"],
                limitations=[reason],
            ),
            False,
            [reason],
        )
    material_articles = list(articles)
    high_impact = [item for item in material_articles if item.materiality is NewsMateriality.HIGH]
    adverse = 0
    aligned = 0
    for article in material_articles:
        sentiment = article.sentiment.value
        if direction is SetupDirection.BULLISH:
            aligned += sentiment == "POSITIVE"
            adverse += sentiment == "NEGATIVE"
        elif direction is SetupDirection.BEARISH:
            aligned += sentiment == "NEGATIVE"
            adverse += sentiment == "POSITIVE"
    score = max(15, min(85, 65 + aligned * 6 - adverse * 12 - len(high_impact) * 12))
    evidence = (
        [f"{len(material_articles)} time-bounded mapped news event(s) were evaluated."]
        if material_articles
        else ["The authorized news feed has no mapped event for this instrument at this time."]
    )
    if high_impact:
        evidence.append(f"{len(high_impact)} high-materiality event(s) impose an event-risk cap.")
    return (
        SetupEvidence(
            key=key,
            availability=feed_availability,
            score=score,
            evidence=evidence,
            rationale_codes=["TIME_BOUNDED_NEWS_CHECK"]
            + (["HIGH_EVENT_RISK"] if high_impact else []),
            limitations=(
                [unavailable_reason]
                if feed_availability is Availability.PARTIAL and unavailable_reason
                else []
            ),
        ),
        bool(high_impact),
        ["High-materiality mapped news can invalidate or delay confirmation."]
        if high_impact
        else [],
    )


class SetupScannerService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        structure_service: StructureService,
        gold_service: GoldIntelligenceService,
        india_service: IndiaIntelligenceService,
        news_service: NewsIntelligenceService,
        profiles: dict[SetupMarket, SetupScoringProfile],
        *,
        action_labels_enabled: bool = False,
        hub: WebSocketHub | None = None,
        alert_center: AlertCenterService | None = None,
        alert_setup_ready_quality: int = 80,
        alerts_setup_invalidation: bool = True,
    ) -> None:
        self._session_factory = session_factory
        self._structure = structure_service
        self._gold = gold_service
        self._india = india_service
        self._news = news_service
        self._profiles = profiles
        self._action_labels_enabled = action_labels_enabled
        self._hub = hub
        self._alert_center = alert_center
        self._alert_setup_ready_quality = alert_setup_ready_quality
        self._alerts_setup_invalidation = alerts_setup_invalidation
        self._instrument_ids: dict[str, UUID] = {}
        self._display_names: dict[str, str] = {}
        self._candidates: dict[str, SetupCandidate] = {}
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        async with self._session_factory() as session:
            instruments = list((await session.scalars(select(Instrument))).all())
            self._instrument_ids = {item.symbol: item.id for item in instruments}
            self._display_names = {item.symbol: item.display_name for item in instruments}
            records = list(
                (
                    await session.scalars(
                        select(SetupCandidateRecord).where(
                            SetupCandidateRecord.engine_version == SETUP_SCANNER_ENGINE_VERSION
                        )
                    )
                ).all()
            )
        for record in records:
            try:
                candidate = SetupCandidate.model_validate(record.current_snapshot)
            except ValueError:
                await logger.awarning(
                    "setup_candidate_snapshot_rejected", candidate_id=str(record.id)
                )
                continue
            self._candidates[candidate.symbol] = candidate
        await self.scan()
        await logger.ainfo(
            "setup_scanner_initialized",
            engine_version=SETUP_SCANNER_ENGINE_VERSION,
            candidates=len(self._candidates),
        )

    async def process_candle(self, candle: NormalizedCandle) -> list[TransportUpdate]:
        if candle.timeframe is not Timeframe.M5:
            return []
        market = (
            SetupMarket.GOLD
            if candle.instrument == "XAUUSD"
            else SetupMarket.INDIA
            if candle.instrument == "NIFTY"
            else None
        )
        if market is None:
            return []
        changed = await self.scan(market)
        return [
            (
                "setup.candidate.update",
                {
                    "id": item.id,
                    "symbol": item.symbol,
                    "market": item.market.value,
                    "as_of": item.as_of.isoformat(),
                    "status": item.status.value,
                    "direction": item.direction.value,
                    "setup_type": item.setup_type.value,
                    "setup_quality": item.setup_quality,
                    "evidence_completeness": item.evidence_completeness,
                    "rank": item.rank,
                    "engine_version": item.engine_version,
                },
            )
            for item in changed
        ] + [
            (
                "setup.scan.update",
                self.summary().model_dump(mode="json"),
            )
        ]

    async def scan(self, market: SetupMarket | None = None) -> list[SetupCandidate]:
        async with self._lock:
            assessments: list[SetupAssessmentInput] = []
            if market in {None, SetupMarket.GOLD} and self._gold.initialized:
                assessments.append(await self._gold_assessment())
            if market in {None, SetupMarket.INDIA}:
                assessments.extend(await self._india_assessments())

            updated: dict[str, SetupCandidate] = {}
            for assessment in assessments:
                previous = self._candidates.get(assessment.symbol)
                candidate = score_setup(
                    candidate_id=previous.id if previous is not None else str(uuid4()),
                    assessment=assessment,
                    profile=self._profiles[assessment.market],
                    action_labels_enabled=self._action_labels_enabled,
                    previous=previous,
                )
                updated[candidate.symbol] = candidate

            combined = {**self._candidates, **updated}
            ranked = [
                item.model_copy(update={"rank": index})
                for index, item in enumerate(sorted(combined.values(), key=self._rank_key), start=1)
            ]
            ranked_by_symbol = {item.symbol: item for item in ranked}
            changed: list[SetupCandidate] = []
            for symbol in updated:
                current = ranked_by_symbol[symbol]
                previous = self._candidates.get(symbol)
                if not self._changed(previous, current):
                    continue
                changed.append(current)
            events = await self._persist([ranked_by_symbol[symbol] for symbol in updated])
            self._candidates = ranked_by_symbol
            if self._alert_center is not None:
                await self._alert_center.publish_events(events)
            return changed

    async def _stage_setup_alerts(
        self,
        session: AsyncSession,
        previous: SetupCandidate | None,
        current: SetupCandidate,
    ) -> list[AlertEvent]:
        """Emit operator alerts for meaningful setup status transitions."""
        if self._alert_center is None or (
            previous is not None and previous.status is current.status
        ):
            return []
        if current.status is SetupStatus.READY:
            severity = (
                AlertSeverity.HIGH
                if current.setup_quality >= self._alert_setup_ready_quality
                else AlertSeverity.MEDIUM
            )
            event, created = await self._alert_center.stage_alert(
                session,
                AlertSourceType.SETUP,
                reference_id=UUID(current.id),
                alert_type="SETUP_READY",
                severity=severity,
                instrument=current.symbol,
                title=f"{current.display_name} setup is ready",
                message=(
                    f"{current.setup_type.value} setup for {current.symbol} reached READY "
                    f"with quality {current.setup_quality}. This is not a trade signal."
                ),
                payload={
                    "candidate_id": current.id,
                    "freshness": current.freshness.value,
                    "quality": current.quality.value,
                    "market": current.market.value,
                    "setup_type": current.setup_type.value,
                    "direction": current.direction.value,
                    "setup_quality": current.setup_quality,
                    "evidence_completeness": current.evidence_completeness,
                    "rank": current.rank,
                    "expires_at": current.expires_at.isoformat(),
                    "engine_version": current.engine_version,
                },
                triggered_at=current.as_of,
                occurrence=_utc(current.as_of).isoformat(),
            )
            return [event] if created else []
        elif (
            previous is not None
            and current.status is SetupStatus.INVALIDATED
            and self._alerts_setup_invalidation
        ):
            event, created = await self._alert_center.stage_alert(
                session,
                AlertSourceType.SETUP,
                reference_id=UUID(current.id),
                alert_type="SETUP_INVALIDATED",
                severity=AlertSeverity.MEDIUM,
                instrument=current.symbol,
                title=f"{current.display_name} setup invalidated",
                message=(
                    f"{current.setup_type.value} setup for {current.symbol} was invalidated"
                    + (f": {current.terminal_reason}" if current.terminal_reason else "")
                    + "."
                ),
                payload={
                    "candidate_id": current.id,
                    "freshness": current.freshness.value,
                    "quality": current.quality.value,
                    "market": current.market.value,
                    "setup_type": current.setup_type.value,
                    "direction": current.direction.value,
                    "terminal_reason": current.terminal_reason,
                    "engine_version": current.engine_version,
                },
                triggered_at=current.as_of,
                occurrence=_utc(current.as_of).isoformat(),
            )
            return [event] if created else []

        return []

    def feed(
        self,
        *,
        market: SetupMarket | None = None,
        statuses: set[SetupStatus] | None = None,
        directions: set[SetupDirection] | None = None,
        minimum_quality: int = 0,
        limit: int = 100,
    ) -> SetupScanFeed:
        all_candidates = sorted(self._candidates.values(), key=lambda item: item.rank or 10_000)
        candidates = [
            item
            for item in all_candidates
            if (market is None or item.market is market)
            and (not statuses or item.status in statuses)
            and (not directions or item.direction in directions)
            and item.setup_quality >= minimum_quality
        ][:limit]
        reason: str | None
        if not all_candidates:
            availability = Availability.UNAVAILABLE
            reason = "No scanner assessment has completed."
            as_of = datetime.now(UTC)
        else:
            availability = (
                Availability.AVAILABLE
                if all(item.evidence_completeness == 100 for item in all_candidates)
                else Availability.PARTIAL
            )
            reason = (
                None
                if availability is Availability.AVAILABLE
                else "Rankings include explicit unavailable evidence; scores were not renormalized."
            )
            as_of = max(item.as_of for item in all_candidates)
        return SetupScanFeed(
            as_of=as_of,
            availability=availability,
            engine_version=SETUP_SCANNER_ENGINE_VERSION,
            scope=market.value if market else "ALL",
            total=len(candidates),
            scanned_instruments=len(all_candidates),
            candidates=candidates,
            active_filters={
                **({"market": market.value} if market else {}),
                **({"statuses": sorted(item.value for item in statuses)} if statuses else {}),
                **({"directions": sorted(item.value for item in directions)} if directions else {}),
                "minimum_quality": str(minimum_quality),
            },
            profiles=list(self._profiles.values()),
            reason=reason,
        )

    def summary(self) -> SetupScanSummary:
        items = list(self._candidates.values())
        feed = self.feed(limit=max(1, len(items)))
        return SetupScanSummary(
            as_of=feed.as_of,
            availability=feed.availability,
            engine_version=SETUP_SCANNER_ENGINE_VERSION,
            scanned_instruments=len(items),
            ready=sum(item.status is SetupStatus.READY for item in items),
            forming=sum(item.status is SetupStatus.FORMING for item in items),
            wait=sum(item.status is SetupStatus.WAIT for item in items),
            invalidated=sum(item.status is SetupStatus.INVALIDATED for item in items),
            expired=sum(item.status is SetupStatus.EXPIRED for item in items),
            gold_candidates=sum(item.market is SetupMarket.GOLD for item in items),
            india_candidates=sum(item.market is SetupMarket.INDIA for item in items),
            average_completeness=(
                round(sum(item.evidence_completeness for item in items) / len(items))
                if items
                else 0
            ),
            reason=feed.reason,
        )

    def candidate(self, symbol: str) -> SetupCandidate:
        normalized = symbol.strip().upper()
        if normalized not in self._candidates:
            raise KeyError(normalized)
        return self._candidates[normalized]

    async def history(self, symbol: str, limit: int = 100) -> SetupHistory:
        normalized = symbol.strip().upper()
        instrument_id = self._instrument_ids.get(normalized)
        if instrument_id is None:
            raise KeyError(normalized)
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(SetupSnapshotRecord)
                        .where(
                            SetupSnapshotRecord.instrument_id == instrument_id,
                            SetupSnapshotRecord.engine_version == SETUP_SCANNER_ENGINE_VERSION,
                        )
                        .order_by(desc(SetupSnapshotRecord.as_of))
                        .limit(limit)
                    )
                ).all()
            )
        snapshots = [SetupCandidate.model_validate(item.snapshot) for item in records]
        return SetupHistory(
            symbol=normalized,
            as_of=snapshots[0].as_of if snapshots else datetime.now(UTC),
            snapshots=snapshots,
        )

    async def _gold_assessment(self) -> SetupAssessmentInput:
        state = self._gold.state()
        direction, direction_notes = direction_from_state(state.structure, state.spot_state)
        structure = structure_evidence(direction, state.structure, state.spot_state)
        liquidity, location, references, confirmation, invalidation = (
            liquidity_and_location_evidence(
                direction=direction,
                snapshot=state.spot_state,
                price=state.quote.value if state.quote is not None else Decimal(0),
                location_key=SetupComponentKey.LOCATION,
            )
        )
        breakout, trigger, setup_type = breakout_evidence(direction, state.spot_state)
        flow = contextual_evidence(
            key=SetupComponentKey.FLOW,
            score=None,
            evidence="",
            unavailable_reason=state.comex_exchange_liquidity.reason
            or "Licensed COMEX flow is unavailable.",
        )
        macro_score: int | None = None
        if state.macro.availability is not Availability.UNAVAILABLE:
            macro_score = {
                "SUPPORTIVE": 78 if direction is SetupDirection.BULLISH else 28,
                "RESTRICTIVE": 78 if direction is SetupDirection.BEARISH else 28,
                "MIXED": 50,
                "UNASSESSED": 40,
            }.get(state.macro.state, 40)
        macro = contextual_evidence(
            key=SetupComponentKey.MACRO,
            score=macro_score,
            evidence=f"Gold macro state is {state.macro.state}.",
            unavailable_reason=(
                "; ".join(state.macro.limitations[:2])
                or "Required time-bounded macro inputs are unavailable."
            ),
            partial=state.macro.availability is Availability.PARTIAL,
        )
        observed_sessions = [item for item in state.sessions.sessions if item.candle_count > 0]
        open_sessions = [item for item in observed_sessions if item.status is SessionStatus.OPEN]
        session = contextual_evidence(
            key=SetupComponentKey.SESSION_CONTEXT,
            score=70 if open_sessions else 55 if observed_sessions else None,
            evidence=(
                f"Observed session context is available across {len(observed_sessions)} "
                "venue window(s)."
            ),
            unavailable_reason="No validated candles exist in the current venue session windows.",
        )
        feed = await self._news.feed(
            as_of=state.as_of, scope="WATCHLIST", assets=["XAUUSD"], limit=50
        )
        news, news_risk, news_risks = _news_evidence(
            feed.availability,
            list(feed.articles),
            direction,
            SetupComponentKey.NEWS_EVENTS,
            feed.reason,
        )
        event_risk = state.event_mode.status is EventModeStatus.ACTIVE
        if event_risk:
            news = news.model_copy(
                update={
                    "score": min(news.score or 25, 25),
                    "evidence": [*news.evidence, state.event_mode.reason],
                    "rationale_codes": [*news.rationale_codes, "ECONOMIC_EVENT_MODE_ACTIVE"],
                }
            )
        counter = direction_notes[-2:]
        if flow.availability is Availability.UNAVAILABLE:
            counter.append(
                "Licensed COMEX flow is missing, so spot structure lacks exchange-flow "
                "confirmation."
            )
        if macro.availability is Availability.UNAVAILABLE:
            counter.append("Macro alignment cannot confirm the structural direction.")
        return SetupAssessmentInput(
            symbol="XAUUSD",
            display_name=self._display_names.get("XAUUSD", "Gold Spot"),
            market=SetupMarket.GOLD,
            as_of=_utc(state.as_of),
            price=state.quote.value if state.quote is not None else Decimal(0),
            direction=direction,
            setup_type=setup_type,
            evidence={
                item.key: item
                for item in (structure, liquidity, flow, macro, breakout, session, news, location)
            },
            trigger_confirmed=trigger,
            high_event_risk=event_risk or news_risk,
            confirmation=confirmation,
            invalidation=invalidation,
            reference_levels=references,
            counter_evidence=list(dict.fromkeys(counter)),
            risks=list(
                dict.fromkeys(
                    news_risks
                    + ([state.event_mode.reason] if event_risk else [])
                    + ["Demo observations are historical and cannot be treated as live."]
                )
            ),
            limitations=state.limitations,
            freshness=state.freshness,
            quality=state.data_quality,
            input_versions={
                "structure": MARKET_STRUCTURE_ENGINE_VERSION,
                "gold": state.engine_version,
                "news": NEWS_INTELLIGENCE_ENGINE_VERSION,
            },
        )

    async def _india_assessments(self) -> list[SetupAssessmentInput]:
        state = self._india.state()
        available_members = [
            item
            for item in state.universe.members
            if item.available and item.price is not None and item.breadth_eligible
        ]
        volume_inputs = await self._volume_inputs(
            [item.symbol for item in available_members], state.as_of
        )
        relative = {item.symbol: item for item in state.relative_strength}
        sectors = {item.sector: item for item in state.sector_rotation.rankings}
        assessments: list[SetupAssessmentInput] = []
        for member in available_members:
            price = member.price
            if price is None:
                continue
            snapshot = None
            structure_state = None
            try:
                candidate_snapshot = self._structure.snapshot(member.symbol, Timeframe.M15)
                candidate_structure = self._structure.multi_timeframe(member.symbol)
                if _utc(candidate_snapshot.as_of) <= _utc(state.as_of) and _utc(
                    candidate_structure.as_of
                ) <= _utc(state.as_of):
                    snapshot = candidate_snapshot
                    structure_state = candidate_structure
            except KeyError:
                pass
            direction, direction_notes = direction_from_state(structure_state, snapshot)
            structure = structure_evidence(direction, structure_state, snapshot)
            liquidity, location, references, confirmation, invalidation = (
                liquidity_and_location_evidence(
                    direction=direction,
                    snapshot=snapshot,
                    price=price,
                    location_key=SetupComponentKey.LOCATION_RISK,
                )
            )
            _, trigger, setup_type = breakout_evidence(direction, snapshot)
            rs = relative.get(member.symbol)
            if setup_type is SetupType.TREND_PULLBACK and rs is not None and rs.score is not None:
                setup_type = SetupType.RELATIVE_STRENGTH_WATCH
            volume_ratio = volume_inputs.get(member.symbol)
            volume = volume_evidence(
                direction=direction,
                volume_ratio=volume_ratio,
                price_change=rs.stock_return_1d if rs is not None else None,
            )
            relative_strength = relative_evidence(
                key=SetupComponentKey.RELATIVE_STRENGTH,
                direction=direction,
                score=rs.score if rs is not None else None,
                label="Market and sector relative strength",
            )
            sector_state = sectors.get(member.sector)
            sector = relative_evidence(
                key=SetupComponentKey.SECTOR,
                direction=direction,
                score=sector_state.score if sector_state is not None else None,
                label=f"{member.sector} sector rotation",
            )
            breadth = breadth_evidence(direction, state.breadth.label)
            feed = await self._news.feed(
                as_of=state.as_of,
                scope="WATCHLIST",
                assets=[member.symbol],
                limit=30,
            )
            news, news_risk, news_risks = _news_evidence(
                feed.availability,
                list(feed.articles),
                direction,
                SetupComponentKey.NEWS,
                feed.reason,
            )
            corporate_events = [
                item
                for item in state.corporate_events.events
                if item.symbol == member.symbol and item.materiality.value == "HIGH"
            ]
            if corporate_events:
                news_risk = True
                news_risks.append("A high-materiality corporate event imposes an event-risk cap.")
                if news.score is not None:
                    news = news.model_copy(update={"score": min(news.score, 25)})
            counter = direction_notes[-2:]
            if rs is None or rs.score is None:
                counter.append("Relative-strength confirmation is unavailable.")
            elif direction is SetupDirection.BULLISH and rs.score < 50:
                counter.append("Relative strength is below neutral despite bullish structure.")
            elif direction is SetupDirection.BEARISH and rs.score > 50:
                counter.append("Relative strength remains above neutral despite bearish structure.")
            if sector_state is None:
                counter.append("Sector rotation confirmation is unavailable for this constituent.")
            assessments.append(
                SetupAssessmentInput(
                    symbol=member.symbol,
                    display_name=member.company,
                    market=SetupMarket.INDIA,
                    as_of=_utc(state.as_of),
                    price=price,
                    direction=direction,
                    setup_type=setup_type,
                    evidence={
                        item.key: item
                        for item in (
                            structure,
                            volume,
                            liquidity,
                            relative_strength,
                            sector,
                            breadth,
                            news,
                            location,
                        )
                    },
                    trigger_confirmed=trigger,
                    high_event_risk=news_risk,
                    confirmation=confirmation,
                    invalidation=invalidation,
                    reference_levels=references,
                    counter_evidence=list(dict.fromkeys(counter)),
                    risks=list(
                        dict.fromkeys(
                            [
                                *news_risks,
                                "The configured NSE universe is intentionally limited and is "
                                "not the full NIFTY 50.",
                                "Demo observations are historical and cannot be treated as live.",
                            ]
                        )
                    ),
                    limitations=state.limitations,
                    freshness=member.freshness,
                    quality=member.quality,
                    input_versions={
                        "structure": MARKET_STRUCTURE_ENGINE_VERSION,
                        "india": INDIA_INTELLIGENCE_ENGINE_VERSION,
                        "news": NEWS_INTELLIGENCE_ENGINE_VERSION,
                    },
                )
            )
        return assessments

    async def _volume_inputs(
        self, symbols: list[str], as_of: datetime
    ) -> dict[str, Decimal | None]:
        instrument_ids = {
            symbol: self._instrument_ids[symbol]
            for symbol in symbols
            if symbol in self._instrument_ids
        }
        if not instrument_ids:
            return {}
        reverse = {value: key for key, value in instrument_ids.items()}
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(Candle)
                        .where(
                            Candle.instrument_id.in_(list(reverse)),
                            Candle.timeframe == Timeframe.D1.value,
                            Candle.timestamp <= _utc(as_of),
                            Candle.quality != DataQuality.INVALID.value,
                        )
                        .order_by(Candle.instrument_id, Candle.timestamp)
                    )
                ).all()
            )
        grouped: dict[str, list[Decimal]] = {symbol: [] for symbol in instrument_ids}
        for record in records:
            if record.volume is not None:
                grouped[reverse[record.instrument_id]].append(Decimal(record.volume))
        result: dict[str, Decimal | None] = {}
        for symbol, values in grouped.items():
            if len(values) < 21:
                result[symbol] = None
                continue
            average = sum(values[-21:-1], Decimal(0)) / Decimal(20)
            result[symbol] = values[-1] / average if average > 0 else None
        return result

    async def _persist(self, candidates: list[SetupCandidate]) -> list[AlertEvent]:
        events: list[AlertEvent] = []
        async with self._session_factory() as session:
            bind = session.get_bind()
            if bind.dialect.name == "postgresql":
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_id)"),
                    {"lock_id": 6_001_006},
                )
            for candidate in candidates:
                instrument_id = self._instrument_ids.get(candidate.symbol)
                if instrument_id is None:
                    raise RuntimeError(f"Scanner instrument is unregistered: {candidate.symbol}")
                record = await session.scalar(
                    select(SetupCandidateRecord).where(
                        SetupCandidateRecord.instrument_id == instrument_id,
                        SetupCandidateRecord.engine_version == SETUP_SCANNER_ENGINE_VERSION,
                    )
                )
                previous = (
                    SetupCandidate.model_validate(record.current_snapshot) if record else None
                )
                if previous is not None and previous.as_of > candidate.as_of:
                    continue
                if record is not None and str(record.id) != candidate.id:
                    candidate = candidate.model_copy(update={"id": str(record.id)})
                payload = candidate.model_dump(mode="json")
                if record is None:
                    record = SetupCandidateRecord(
                        id=UUID(candidate.id),
                        instrument_id=instrument_id,
                        market=candidate.market.value,
                        setup_type=candidate.setup_type.value,
                        direction=candidate.direction.value,
                        status=candidate.status.value,
                        quality_score=candidate.setup_quality,
                        evidence_completeness=candidate.evidence_completeness,
                        as_of=candidate.as_of,
                        detected_at=candidate.detected_at,
                        expires_at=candidate.expires_at,
                        engine_version=candidate.engine_version,
                        scoring_profile=candidate.scoring_profile,
                        current_snapshot=payload,
                    )
                    session.add(record)
                    await session.flush()
                else:
                    record.market = candidate.market.value
                    record.setup_type = candidate.setup_type.value
                    record.direction = candidate.direction.value
                    record.status = candidate.status.value
                    record.quality_score = candidate.setup_quality
                    record.evidence_completeness = candidate.evidence_completeness
                    record.as_of = candidate.as_of
                    record.detected_at = candidate.detected_at
                    record.expires_at = candidate.expires_at
                    record.scoring_profile = candidate.scoring_profile
                    record.current_snapshot = payload
                existing_snapshot = await session.scalar(
                    select(SetupSnapshotRecord.id).where(
                        SetupSnapshotRecord.candidate_id == record.id,
                        SetupSnapshotRecord.as_of == candidate.as_of,
                        SetupSnapshotRecord.engine_version == candidate.engine_version,
                    )
                )
                if existing_snapshot is None:
                    session.add(
                        SetupSnapshotRecord(
                            candidate_id=record.id,
                            instrument_id=instrument_id,
                            as_of=candidate.as_of,
                            status=candidate.status.value,
                            direction=candidate.direction.value,
                            quality_score=candidate.setup_quality,
                            evidence_completeness=candidate.evidence_completeness,
                            engine_version=candidate.engine_version,
                            snapshot=payload,
                        )
                    )
                events.extend(await self._stage_setup_alerts(session, previous, candidate))
            await session.commit()
        return events

    @staticmethod
    def _rank_key(candidate: SetupCandidate) -> tuple[int, int, int, str]:
        priority = {
            SetupStatus.READY: 0,
            SetupStatus.FORMING: 1,
            SetupStatus.WAIT: 2,
            SetupStatus.INVALIDATED: 3,
            SetupStatus.EXPIRED: 4,
        }
        return (
            priority[candidate.status],
            -candidate.setup_quality,
            -candidate.evidence_completeness,
            candidate.symbol,
        )

    @staticmethod
    def _changed(previous: SetupCandidate | None, current: SetupCandidate) -> bool:
        if previous is None:
            return True
        return previous.model_copy(update={"rank": current.rank}) != current
