from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.engines.gold.schemas import Availability, EvidenceQuality
from app.engines.news import (
    NEWS_INTELLIGENCE_ENGINE_VERSION,
    article_expiry,
    canonicalize_source_reference,
    classify_news,
    content_fingerprint,
    decayed_importance,
    extract_and_map_entities,
    headline_similarity,
    normalize_headline,
)
from app.engines.news.schemas import (
    ExtractedNewsEntity,
    NewsAlertFeed,
    NewsAlertSeverity,
    NewsAlertStatus,
    NewsArticle,
    NewsAssetLink,
    NewsCategory,
    NewsFeed,
    NewsImpactAlert,
    NewsIngestionResult,
    NewsLinkType,
    NewsMarketReaction,
    NewsMateriality,
    NewsProviderCapability,
    RawNewsArticle,
    RegistryNewsEntity,
)
from app.models.health import DataSourceHealth
from app.models.instrument import Instrument
from app.models.market_data import Candle
from app.models.news import (
    AlertRecord,
    NewsArticleRecord,
    NewsAssetLinkRecord,
    NewsEntityRecord,
)
from app.providers.news import NewsProvider
from app.schemas.alerts import AlertEvent, AlertSeverity, AlertSourceType
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.services.alerts import AlertCenterService
from app.services.health import record_source_health
from app.websocket.hub import WebSocketHub

logger = structlog.get_logger(__name__)

MACRO_CATEGORIES = {
    NewsCategory.MACRO,
    NewsCategory.MONETARY_POLICY,
    NewsCategory.INFLATION,
    NewsCategory.LABOR,
    NewsCategory.GEOPOLITICS,
}
CORPORATE_CATEGORIES = set(NewsCategory) - MACRO_CATEGORIES - {NewsCategory.OTHER}


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class NewsIntelligenceService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        provider: NewsProvider,
        *,
        hub: WebSocketHub | None = None,
        alert_importance_threshold: int = 75,
        reaction_window_minutes: int = 60,
        reaction_threshold_percent: Decimal | float = Decimal("0.35"),
        alert_center: AlertCenterService | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._provider = provider
        self._hub = hub
        self._alert_center = alert_center
        self._alert_threshold = alert_importance_threshold
        self._reaction_window = reaction_window_minutes
        self._reaction_threshold = Decimal(str(reaction_threshold_percent))
        self._registry: list[RegistryNewsEntity] = []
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
            self._instrument_ids = {item.symbol: item.id for item in instruments}
            self._registry = [
                RegistryNewsEntity(
                    symbol=item.symbol,
                    company=item.display_name,
                    market=item.market,
                    asset_class=item.asset_class,
                    sector=(
                        str(item.metadata_record.attributes.get("sector"))
                        if item.metadata_record is not None
                        and item.metadata_record.attributes.get("sector")
                        else None
                    ),
                )
                for item in instruments
            ]
            capability = self._provider.capability(datetime.now(UTC))
            await self._record_capability(session, capability)
            await session.commit()
        await logger.ainfo(
            "news_intelligence_initialized",
            engine_version=NEWS_INTELLIGENCE_ENGINE_VERSION,
            provider=self._provider.descriptor.name,
            availability=capability.availability.value,
        )

    def capability(self, as_of: datetime | None = None) -> NewsProviderCapability:
        return self._provider.capability(_utc(as_of or datetime.now(UTC)))

    async def poll(self, limit: int = 200) -> list[NewsIngestionResult]:
        capability = self.capability()
        if capability.availability is Availability.UNAVAILABLE:
            async with self._session_factory() as session:
                await self._record_capability(session, capability)
                await session.commit()
            return []
        async with self._session_factory() as session:
            since = await session.scalar(
                select(NewsArticleRecord.published_at)
                .where(NewsArticleRecord.source == self._provider.descriptor.name)
                .order_by(desc(NewsArticleRecord.published_at))
                .limit(1)
            )
        try:
            articles = await self._provider.fetch_since(_utc(since) if since else None, limit)
        except Exception as exc:
            async with self._session_factory() as session:
                await record_source_health(
                    session,
                    provider=self._provider.descriptor.name,
                    capability="news",
                    status=Freshness.UNAVAILABLE.value,
                    latency_ms=None,
                    message="Authorized news provider polling failed.",
                    details={"error_type": type(exc).__name__},
                    failed=True,
                )
                await session.commit()
            await logger.aexception(
                "news_provider_poll_failed",
                provider=self._provider.descriptor.name,
                error_type=type(exc).__name__,
            )
            return []

        results: list[NewsIngestionResult] = []
        failures = 0
        for article in articles:
            try:
                results.append(await self.ingest(article))
            except Exception as exc:
                failures += 1
                await logger.aexception(
                    "news_article_rejected",
                    provider=article.source,
                    provider_article_id=article.provider_article_id,
                    error_type=type(exc).__name__,
                )
        async with self._session_factory() as session:
            await record_source_health(
                session,
                provider=self._provider.descriptor.name,
                capability="news",
                status=capability.freshness.value,
                latency_ms=None,
                message=None if not failures else f"{failures} article records were rejected.",
                details={"received": len(articles), "accepted": len(results), "rejected": failures},
                failed=False,
            )
            await session.commit()
        return results

    async def ingest(self, article: RawNewsArticle) -> NewsIngestionResult:
        if article.quality is DataQuality.INVALID:
            raise ValueError("invalid news records cannot enter the intelligence pipeline")
        if article.freshness is Freshness.UNAVAILABLE:
            raise ValueError("unavailable news records do not contain an observation")
        if not self._registry:
            await self.initialize()

        canonical_reference = canonicalize_source_reference(article.source_reference)
        fingerprint = content_fingerprint(article.title, article.content_text)
        normalized_title = normalize_headline(article.title)
        entities, links = extract_and_map_entities(article, self._registry)
        classification = classify_news(article, entities)
        expires_at = article_expiry(
            article.published_at, classification.materiality, classification.category
        )

        async with self._session_factory() as session:
            duplicate, duplicate_reason = await self._find_duplicate(
                session,
                article,
                canonical_reference,
                fingerprint,
                normalized_title,
            )
            if duplicate is not None:
                return NewsIngestionResult(
                    article_id=str(duplicate.id),
                    created=False,
                    duplicate_reason=duplicate_reason,
                )

            reactions = await self._market_reactions(
                session, article, links, _utc(article.received_at)
            )
            record = NewsArticleRecord(
                provider_article_id=article.provider_article_id,
                source=article.source,
                source_tier=article.source_tier.value,
                source_reference=article.source_reference,
                canonical_source_reference=canonical_reference,
                title=article.title,
                normalized_title=normalized_title,
                summary=article.summary,
                content_text=article.content_text,
                content_fingerprint=fingerprint,
                published_at=_utc(article.published_at),
                received_at=_utc(article.received_at),
                language=article.language,
                category=classification.category.value,
                sentiment=classification.sentiment.value,
                materiality=classification.materiality.value,
                evidence_quality=classification.evidence_quality.value,
                importance=classification.importance,
                classification_metadata=classification.model_dump(mode="json"),
                reaction_payload=[item.model_dump(mode="json") for item in reactions],
                market_reaction_confirmed=any(item.confirmed for item in reactions),
                expires_at=_utc(expires_at),
                engine_version=NEWS_INTELLIGENCE_ENGINE_VERSION,
                freshness=article.freshness.value,
                quality=article.quality.value,
            )
            session.add(record)
            await session.flush()
            session.add_all(
                [self._entity_record(record.id, item) for item in entities]
                + [self._link_record(record.id, item) for item in links]
            )
            alert_records = self._build_alerts(record, links, classification.importance)
            session.add_all(alert_records)
            await session.flush()
            article_id = str(record.id)
            alert_ids = [str(item.id) for item in alert_records]
            center_events: list[AlertEvent] = []
            if self._alert_center is not None:
                for item in alert_records:
                    event, created = await self._alert_center.stage_alert(
                        session,
                        AlertSourceType.NEWS,
                        reference_id=item.article_id,
                        alert_type=item.alert_type,
                        severity=AlertSeverity(item.severity),
                        instrument=item.instrument,
                        title=item.title,
                        message=item.message,
                        payload={
                            **item.payload,
                            "freshness": article.freshness.value,
                            "quality": article.quality.value,
                        },
                        triggered_at=item.triggered_at,
                    )
                    if created:
                        center_events.append(event)
            await session.commit()

        if self._alert_center is not None:
            await self._alert_center.publish_events(center_events)
        if self._hub is not None:
            affected_assets = [
                item.value for item in links if item.link_type is NewsLinkType.INSTRUMENT
            ]
            affected_sectors = [
                item.value for item in links if item.link_type is NewsLinkType.SECTOR
            ]
            payload = {
                "id": article_id,
                "title": article.title,
                "source": article.source,
                "source_tier": article.source_tier.value,
                "published_at": article.published_at.isoformat(),
                "category": classification.category.value,
                "materiality": classification.materiality.value,
                "importance": classification.importance,
                "affected_assets": affected_assets,
                "affected_sectors": affected_sectors,
                "market_reaction_confirmed": any(item.confirmed for item in reactions),
                "alert_ids": alert_ids,
            }
            instruments = affected_assets or ["SYSTEM"]
            for instrument in instruments:
                await self._hub.publish("news.event", instrument, payload)
        return NewsIngestionResult(
            article_id=article_id,
            created=True,
            alert_ids=alert_ids,
        )

    async def feed(
        self,
        *,
        as_of: datetime | None = None,
        scope: str = "ALL",
        category: NewsCategory | None = None,
        materiality: NewsMateriality | None = None,
        assets: list[str] | None = None,
        limit: int = 100,
    ) -> NewsFeed:
        normalized_as_of = _utc(as_of or datetime.now(UTC))
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(NewsArticleRecord)
                        .where(
                            NewsArticleRecord.published_at <= normalized_as_of,
                            NewsArticleRecord.received_at <= normalized_as_of,
                        )
                        .order_by(desc(NewsArticleRecord.published_at))
                        .limit(500)
                    )
                ).all()
            )
            entities, links = await self._related_records(session, [item.id for item in records])
        requested_assets = {item.strip().upper() for item in assets or [] if item.strip()}
        india_assets = {item.symbol for item in self._registry if item.market == "INDIA"}
        filtered: list[NewsArticle] = []
        for record in records:
            record_links = links.get(record.id, [])
            linked_assets = {
                item.value
                for item in record_links
                if item.link_type == NewsLinkType.INSTRUMENT.value
            }
            record_category = NewsCategory(record.category)
            if category is not None and record_category is not category:
                continue
            if materiality is not None and NewsMateriality(record.materiality) is not materiality:
                continue
            if requested_assets and not requested_assets.intersection(linked_assets):
                continue
            normalized_scope = scope.strip().upper()
            if normalized_scope == "GOLD" and "XAUUSD" not in linked_assets:
                continue
            if normalized_scope == "INDIA" and not india_assets.intersection(linked_assets):
                continue
            if normalized_scope == "MACRO" and record_category not in MACRO_CATEGORIES:
                continue
            if normalized_scope == "CORPORATE" and record_category not in CORPORATE_CATEGORIES:
                continue
            if (
                normalized_scope == "HIGH_IMPACT"
                and NewsMateriality(record.materiality) is not NewsMateriality.HIGH
            ):
                continue
            filtered.append(
                self._to_article(
                    record,
                    entities.get(record.id, []),
                    record_links,
                    normalized_as_of,
                )
            )
            if len(filtered) >= limit:
                break
        capability = self.capability(normalized_as_of)
        availability = (
            Availability.AVAILABLE
            if capability.availability is Availability.AVAILABLE
            else Availability.PARTIAL
            if filtered
            else Availability.UNAVAILABLE
        )
        return NewsFeed(
            as_of=normalized_as_of,
            availability=availability,
            total=len(filtered),
            articles=filtered,
            capability=capability,
            active_filters={
                "scope": scope.strip().upper(),
                **({"category": category.value} if category else {}),
                **({"materiality": materiality.value} if materiality else {}),
                **({"assets": sorted(requested_assets)} if requested_assets else {}),
            },
            reason=(capability.reason if availability is not Availability.AVAILABLE else None),
        )

    async def article(self, article_id: UUID, as_of: datetime | None = None) -> NewsArticle:
        normalized_as_of = _utc(as_of or datetime.now(UTC))
        async with self._session_factory() as session:
            record = await session.get(NewsArticleRecord, article_id)
            if (
                record is None
                or _utc(record.published_at) > normalized_as_of
                or _utc(record.received_at) > normalized_as_of
            ):
                raise KeyError(article_id)
            entities, links = await self._related_records(session, [article_id])
        return self._to_article(
            record,
            entities.get(article_id, []),
            links.get(article_id, []),
            normalized_as_of,
        )

    async def alerts(self, limit: int = 100) -> NewsAlertFeed:
        async with self._session_factory() as session:
            records = list(
                (
                    await session.scalars(
                        select(AlertRecord).order_by(desc(AlertRecord.triggered_at)).limit(limit)
                    )
                ).all()
            )
        return NewsAlertFeed(
            as_of=datetime.now(UTC),
            alerts=[
                NewsImpactAlert(
                    id=str(item.id),
                    article_id=str(item.article_id),
                    alert_type=item.alert_type,
                    severity=NewsAlertSeverity(item.severity),
                    instrument=item.instrument,
                    title=item.title,
                    message=item.message,
                    triggered_at=_utc(item.triggered_at),
                    status=NewsAlertStatus(item.status),
                    payload=item.payload,
                )
                for item in records
            ],
        )

    async def _find_duplicate(
        self,
        session: AsyncSession,
        article: RawNewsArticle,
        canonical_reference: str,
        fingerprint: str,
        normalized_title: str,
    ) -> tuple[NewsArticleRecord | None, str | None]:
        exact = await session.scalar(
            select(NewsArticleRecord).where(
                or_(
                    (NewsArticleRecord.provider_article_id == article.provider_article_id)
                    & (NewsArticleRecord.source == article.source),
                    NewsArticleRecord.content_fingerprint == fingerprint,
                    NewsArticleRecord.canonical_source_reference == canonical_reference,
                )
            )
        )
        if exact is not None:
            reason = (
                "PROVIDER_ID"
                if exact.provider_article_id == article.provider_article_id
                and exact.source == article.source
                else "CONTENT_FINGERPRINT"
                if exact.content_fingerprint == fingerprint
                else "CANONICAL_REFERENCE"
            )
            return exact, reason
        candidates = list(
            (
                await session.scalars(
                    select(NewsArticleRecord).where(
                        NewsArticleRecord.published_at
                        >= _utc(article.published_at) - timedelta(hours=24),
                        NewsArticleRecord.published_at
                        <= _utc(article.published_at) + timedelta(hours=24),
                    )
                )
            ).all()
        )
        for candidate in candidates:
            if headline_similarity(normalized_title, candidate.normalized_title) >= 0.88:
                return candidate, "NEAR_DUPLICATE_HEADLINE"
        return None, None

    async def _market_reactions(
        self,
        session: AsyncSession,
        article: RawNewsArticle,
        links: list[NewsAssetLink],
        as_of: datetime,
    ) -> list[NewsMarketReaction]:
        results: list[NewsMarketReaction] = []
        end = min(as_of, _utc(article.published_at) + timedelta(minutes=self._reaction_window))
        for symbol in dict.fromkeys(
            item.value for item in links if item.link_type is NewsLinkType.INSTRUMENT
        ):
            instrument_id = self._instrument_ids.get(symbol)
            if instrument_id is None:
                continue
            baseline = await session.scalar(
                select(Candle)
                .where(
                    Candle.instrument_id == instrument_id,
                    Candle.timeframe == Timeframe.M5.value,
                    Candle.timestamp <= _utc(article.published_at),
                    Candle.quality != DataQuality.INVALID.value,
                )
                .order_by(desc(Candle.timestamp))
                .limit(1)
            )
            observed = await session.scalar(
                select(Candle)
                .where(
                    Candle.instrument_id == instrument_id,
                    Candle.timeframe == Timeframe.M5.value,
                    Candle.timestamp > _utc(article.published_at),
                    Candle.timestamp <= end,
                    Candle.quality != DataQuality.INVALID.value,
                )
                .order_by(desc(Candle.timestamp))
                .limit(1)
            )
            if baseline is None or observed is None:
                results.append(
                    NewsMarketReaction(
                        symbol=symbol,
                        availability=Availability.UNAVAILABLE,
                        as_of=as_of,
                        window_minutes=self._reaction_window,
                        reason="Pre-event and post-event validated candles are both required.",
                    )
                )
                continue
            baseline_close = Decimal(baseline.close)
            change = (
                (Decimal(observed.close) - baseline_close) / baseline_close * Decimal(100)
                if baseline_close
                else None
            )
            volume_ratio = (
                Decimal(observed.volume) / Decimal(baseline.volume)
                if observed.volume is not None
                and baseline.volume is not None
                and Decimal(baseline.volume) > 0
                else None
            )
            results.append(
                NewsMarketReaction(
                    symbol=symbol,
                    availability=Availability.AVAILABLE,
                    as_of=as_of,
                    window_minutes=self._reaction_window,
                    baseline_at=_utc(baseline.timestamp),
                    observed_at=_utc(observed.timestamp),
                    price_change_percent=change,
                    volume_ratio=volume_ratio,
                    confirmed=change is not None and abs(change) >= self._reaction_threshold,
                    reason=(
                        "Measured threshold reached; temporal association is not causation."
                        if change is not None and abs(change) >= self._reaction_threshold
                        else "Measured move did not reach the configured reaction threshold."
                    ),
                )
            )
        return results

    def _build_alerts(
        self,
        article: NewsArticleRecord,
        links: list[NewsAssetLink],
        importance: int,
    ) -> list[AlertRecord]:
        if (
            NewsMateriality(article.materiality) is not NewsMateriality.HIGH
            or importance < self._alert_threshold
            or EvidenceQuality(article.evidence_quality)
            not in {EvidenceQuality.HIGH, EvidenceQuality.MEDIUM}
        ):
            return []
        instruments: list[str | None] = list(
            dict.fromkeys(item.value for item in links if item.link_type is NewsLinkType.INSTRUMENT)
        ) or [None]
        return [
            AlertRecord(
                article_id=article.id,
                alert_type="NEWS_IMPACT",
                severity=NewsAlertSeverity.HIGH.value,
                instrument=instrument,
                title=f"High-impact {article.category.replace('_', ' ').lower()} event",
                message=(
                    f"{article.source} published a high-materiality event. "
                    "Review normalized evidence and measured reaction; this is not a trade signal."
                ),
                triggered_at=_utc(article.received_at),
                status=NewsAlertStatus.ACTIVE.value,
                payload={
                    "article_id": str(article.id),
                    "importance": importance,
                    "source": article.source,
                    "category": article.category,
                    "materiality": article.materiality,
                },
            )
            for instrument in instruments
        ]

    @staticmethod
    async def _related_records(
        session: AsyncSession, article_ids: list[UUID]
    ) -> tuple[
        dict[UUID, list[NewsEntityRecord]],
        dict[UUID, list[NewsAssetLinkRecord]],
    ]:
        if not article_ids:
            return {}, {}
        entity_records = list(
            (
                await session.scalars(
                    select(NewsEntityRecord).where(NewsEntityRecord.article_id.in_(article_ids))
                )
            ).all()
        )
        link_records = list(
            (
                await session.scalars(
                    select(NewsAssetLinkRecord).where(
                        NewsAssetLinkRecord.article_id.in_(article_ids)
                    )
                )
            ).all()
        )
        entities: dict[UUID, list[NewsEntityRecord]] = {}
        links: dict[UUID, list[NewsAssetLinkRecord]] = {}
        for entity_record in entity_records:
            entities.setdefault(entity_record.article_id, []).append(entity_record)
        for link_record in link_records:
            links.setdefault(link_record.article_id, []).append(link_record)
        return entities, links

    @staticmethod
    def _to_article(
        record: NewsArticleRecord,
        entities: list[NewsEntityRecord],
        links: list[NewsAssetLinkRecord],
        as_of: datetime,
    ) -> NewsArticle:
        materiality = NewsMateriality(record.materiality)
        category = NewsCategory(record.category)
        current_importance = decayed_importance(
            record.importance,
            _utc(record.published_at),
            as_of,
            materiality,
            category,
        )
        reactions = [NewsMarketReaction.model_validate(item) for item in record.reaction_payload]
        return NewsArticle(
            id=str(record.id),
            provider_article_id=record.provider_article_id,
            source=record.source,
            source_tier=record.source_tier,
            source_reference=record.source_reference,
            title=record.title,
            summary=record.summary,
            published_at=_utc(record.published_at),
            received_at=_utc(record.received_at),
            language=record.language,
            category=category,
            sentiment=record.sentiment,
            materiality=materiality,
            evidence_quality=record.evidence_quality,
            original_importance=record.importance,
            current_importance=current_importance,
            entities=[
                ExtractedNewsEntity(
                    entity_type=item.entity_type,
                    value=item.value,
                    normalized_value=item.normalized_value,
                    extraction_method=item.extraction_method,
                    confidence=item.confidence,
                )
                for item in entities
            ],
            affected_assets=sorted(
                item.value for item in links if item.link_type == NewsLinkType.INSTRUMENT.value
            ),
            affected_sectors=sorted(
                item.value for item in links if item.link_type == NewsLinkType.SECTOR.value
            ),
            reactions=reactions,
            market_reaction_confirmed=record.market_reaction_confirmed,
            engine_version=record.engine_version,
            freshness=(
                Freshness.STALE if as_of > _utc(record.expires_at) else Freshness(record.freshness)
            ),
            quality=record.quality,
            expires_at=_utc(record.expires_at),
        )

    @staticmethod
    def _entity_record(article_id: UUID, entity: ExtractedNewsEntity) -> NewsEntityRecord:
        return NewsEntityRecord(
            article_id=article_id,
            entity_type=entity.entity_type.value,
            value=entity.value,
            normalized_value=entity.normalized_value,
            extraction_method=entity.extraction_method.value,
            confidence=entity.confidence,
        )

    @staticmethod
    def _link_record(article_id: UUID, link: NewsAssetLink) -> NewsAssetLinkRecord:
        return NewsAssetLinkRecord(
            article_id=article_id,
            link_type=link.link_type.value,
            value=link.value,
            mapping_method=link.mapping_method.value,
            confidence=link.confidence,
        )

    async def _record_capability(
        self, session: AsyncSession, capability: NewsProviderCapability
    ) -> DataSourceHealth:
        return await record_source_health(
            session,
            provider=capability.provider or self._provider.descriptor.name,
            capability="news",
            status=capability.freshness.value,
            latency_ms=None,
            message=capability.reason,
            details={
                "availability": capability.availability.value,
                "source_tier": (capability.source_tier.value if capability.source_tier else None),
                "authorized": self._provider.descriptor.authorized,
            },
            failed=capability.availability is Availability.UNAVAILABLE,
        )
