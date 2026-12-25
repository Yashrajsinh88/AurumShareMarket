from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import Availability
from app.engines.news.schemas import (
    NewsProviderCapability,
    NewsSourceTier,
    RawNewsArticle,
)
from app.engines.setups.schemas import SetupAssessmentInput, SetupMarket
from app.models.alerts import AlertEventRecord
from app.models.setup import SetupCandidateRecord
from app.providers.demo import DemoMarketDataProvider
from app.providers.news import NewsProvider, NewsProviderDescriptor, UnavailableNewsProvider
from app.schemas.alerts import AlertSourceType
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.services.alerts import AlertCenterService
from app.services.gold import GoldIntelligenceService
from app.services.india import IndiaIntelligenceService
from app.services.instruments import seed_instrument_registry
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.services.setups import SetupScannerService
from app.services.structure import StructureService
from app.tests.test_setup_scoring import AS_OF, PROFILES, assessment
from app.websocket.hub import WebSocketHub


class AuthorizedFixtureNewsProvider(NewsProvider):
    descriptor = NewsProviderDescriptor(
        name="official_test_feed",
        display_name="Authorized official test feed",
        source_tier=NewsSourceTier.OFFICIAL,
        authorized=True,
    )

    def __init__(self, articles: list[RawNewsArticle] | None = None) -> None:
        self.articles = articles or []

    async def fetch_since(self, since: datetime | None, limit: int) -> list[RawNewsArticle]:
        return [item for item in self.articles if since is None or item.published_at > since][
            :limit
        ]

    def capability(self, as_of: datetime) -> NewsProviderCapability:
        return NewsProviderCapability(
            availability=Availability.AVAILABLE,
            as_of=as_of,
            provider=self.descriptor.name,
            source_tier=self.descriptor.source_tier,
            freshness=Freshness.LIVE,
            quality=DataQuality.VALID,
            reason=None,
        )


async def test_news_ingest_mirrors_alerts_into_alert_center(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    market = MarketStreamService(
        provider=DemoMarketDataProvider(),
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
    )
    await market.initialize()
    gold_candles = await market.candles("XAUUSD", Timeframe.M5, 20)
    raw = RawNewsArticle(
        provider_article_id="fed-2026-001",
        source="Federal Reserve",
        source_tier=NewsSourceTier.OFFICIAL,
        source_reference="https://federalreserve.gov/releases/001",
        title="Federal Reserve publishes monetary policy rate decision for Gold markets",
        summary="The official policy statement describes the interest rate decision.",
        content_text="Authorized official content: the policy decision.",
        published_at=gold_candles[-12].timestamp,
        received_at=gold_candles[-1].timestamp,
        language="en",
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.VALID,
    )
    provider = AuthorizedFixtureNewsProvider([raw])
    alert_center = AlertCenterService(session_factory)
    news = NewsIntelligenceService(session_factory, provider, alert_center=alert_center)
    await news.initialize()
    result = await news.ingest(raw)
    assert result.created
    assert result.alert_ids  # the legacy news alert is created
    async with session_factory() as session:
        mirrored = await session.scalar(
            select(func.count())
            .select_from(AlertEventRecord)
            .where(AlertEventRecord.source_type == AlertSourceType.NEWS.value)
        )
    assert mirrored == 1


async def test_setup_alerts_commit_with_candidates_and_survive_repeated_transitions(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with session_factory() as session:
        await seed_instrument_registry(session)
        await session.commit()
    structure = StructureService(session_factory)
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    center = AlertCenterService(session_factory)
    scanner = SetupScannerService(
        session_factory,
        structure,
        GoldIntelligenceService(session_factory, structure),
        IndiaIntelligenceService(session_factory, structure),
        news,
        PROFILES,
        alert_center=center,
    )
    current = assessment(score=72, trigger=False)

    async def india_assessments() -> list[SetupAssessmentInput]:
        return [current]

    async def gold_assessment() -> SetupAssessmentInput:
        return current

    monkeypatch.setattr(scanner, "_india_assessments", india_assessments)
    monkeypatch.setattr(scanner, "_gold_assessment", gold_assessment)
    await scanner.initialize()
    assert (await center.summary()).total == 0
    current = assessment(as_of=AS_OF + timedelta(minutes=5))
    await scanner.scan(SetupMarket.INDIA)
    first = await center.feed()
    assert first.total == 1
    assert first.alerts[0].freshness is Freshness.HISTORICAL
    assert first.alerts[0].alert_type == "SETUP_READY"
    await scanner.scan(SetupMarket.INDIA)
    assert (await center.summary()).total == 1
    current = assessment(score=72, trigger=False, as_of=AS_OF + timedelta(minutes=10))
    await scanner.scan(SetupMarket.INDIA)
    current = assessment(as_of=AS_OF + timedelta(minutes=15))
    await scanner.scan(SetupMarket.INDIA)
    assert (await center.summary()).total == 2
    # A failure staging an alert rolls the candidate and snapshot back as well.
    current = assessment(score=72, trigger=False, as_of=AS_OF + timedelta(minutes=20))
    await scanner.scan(SetupMarket.INDIA)

    async def fail_stage(*args: object, **kwargs: object) -> None:
        raise RuntimeError("write failure")

    monkeypatch.setattr(center, "stage_alert", fail_stage)
    current = assessment(as_of=AS_OF + timedelta(minutes=25))
    with pytest.raises(RuntimeError, match="write failure"):
        await scanner.scan(SetupMarket.INDIA)
    assert (await center.summary()).total == 2
    assert scanner.feed().candidates[0].status.value == "FORMING"
    async with session_factory() as session:
        candidate = await session.scalar(select(SetupCandidateRecord))
        assert candidate is not None
        assert candidate.status == "FORMING"
