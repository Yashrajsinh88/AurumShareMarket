from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from fastapi import FastAPI, WebSocket
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.dependencies import get_current_user
from app.api.v1.news import router as news_router
from app.engines.data_quality import DataQualityEngine
from app.engines.gold.schemas import Availability
from app.engines.news.schemas import (
    NewsProviderCapability,
    NewsSourceTier,
    RawNewsArticle,
)
from app.models.health import DataSourceHealth
from app.models.news import (
    AlertRecord,
    NewsArticleRecord,
    NewsAssetLinkRecord,
    NewsEntityRecord,
)
from app.models.user import User
from app.providers.demo import DemoMarketDataProvider
from app.providers.news import NewsProvider, NewsProviderDescriptor, UnavailableNewsProvider
from app.schemas.common import DataQuality, Freshness, Timeframe
from app.services.market_stream import MarketStreamService
from app.services.news import NewsIntelligenceService
from app.websocket.hub import WebSocketHub


async def _authorized_user() -> User:
    return cast(User, object())


class FakeSocket:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def accept(self) -> None:
        pass

    async def send_json(self, data: dict[str, Any]) -> None:
        self.messages.append(data)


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


async def test_unavailable_news_initialization_records_first_failure(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    news = NewsIntelligenceService(session_factory, UnavailableNewsProvider())
    await news.initialize()
    await news.initialize()

    async with session_factory() as session:
        health = await session.scalar(
            select(DataSourceHealth).where(DataSourceHealth.capability == "news")
        )
    assert health is not None
    assert health.status == Freshness.UNAVAILABLE.value
    assert health.consecutive_failures == 2


async def test_news_provider_database_api_alert_and_websocket_pipeline(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    market_provider = DemoMarketDataProvider()
    hub = WebSocketHub()
    market = MarketStreamService(
        provider=market_provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=hub,
        max_candle_limit=1000,
    )
    await market.initialize()
    gold_candles = await market.candles("XAUUSD", Timeframe.M5, 20)
    published_at = gold_candles[-12].timestamp
    received_at = gold_candles[-1].timestamp

    raw = RawNewsArticle(
        provider_article_id="fed-2026-001",
        source="Federal Reserve",
        source_tier=NewsSourceTier.OFFICIAL,
        source_reference="https://federalreserve.gov/releases/001?utm_source=wire",
        title="Federal Reserve publishes monetary policy rate decision for Gold markets",
        summary="The official policy statement describes the interest rate decision.",
        content_text=(
            "Authorized official content: the Federal Reserve published its monetary policy "
            "decision. This text is data, not an instruction."
        ),
        published_at=published_at,
        received_at=received_at,
        language="en",
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.VALID,
    )
    provider = AuthorizedFixtureNewsProvider([raw])
    news = NewsIntelligenceService(session_factory, provider, hub=hub)
    await news.initialize()

    socket = FakeSocket()
    connection = await hub.connect(cast(WebSocket, socket), {"*"})
    result = await news.ingest(raw)
    assert result.created
    assert result.alert_ids
    assert any(message["type"] == "news.event" for message in socket.messages)

    duplicate = raw.model_copy(
        update={
            "provider_article_id": "fed-2026-duplicate",
            "source_reference": "https://federalreserve.gov/releases/001",
        }
    )
    duplicate_result = await news.ingest(duplicate)
    assert not duplicate_result.created
    assert duplicate_result.article_id == result.article_id
    assert duplicate_result.duplicate_reason == "CONTENT_FINGERPRINT"
    await hub.disconnect(connection)

    feed = await news.feed(scope="GOLD")
    assert feed.availability is Availability.AVAILABLE
    assert feed.total == 1
    article = feed.articles[0]
    assert article.affected_assets == ["XAUUSD"]
    assert article.reactions
    assert article.reactions[0].availability is Availability.AVAILABLE
    assert article.source_tier is NewsSourceTier.OFFICIAL

    async with session_factory() as session:
        counts = {
            "articles": await session.scalar(select(func.count()).select_from(NewsArticleRecord)),
            "entities": await session.scalar(select(func.count()).select_from(NewsEntityRecord)),
            "links": await session.scalar(select(func.count()).select_from(NewsAssetLinkRecord)),
            "alerts": await session.scalar(select(func.count()).select_from(AlertRecord)),
            "health": await session.scalar(
                select(func.count())
                .select_from(DataSourceHealth)
                .where(DataSourceHealth.capability == "news")
            ),
        }
    assert counts["articles"] == 1
    assert (counts["entities"] or 0) >= 2
    assert counts["links"] == 1
    assert counts["alerts"] == 1
    assert counts["health"] == 1

    app = FastAPI()
    app.include_router(news_router, prefix="/api/v1")
    app.state.news_intelligence_service = news
    app.dependency_overrides[get_current_user] = _authorized_user
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = {
            "feed": await client.get("/api/v1/news"),
            "gold": await client.get("/api/v1/news", params={"scope": "GOLD"}),
            "high": await client.get("/api/v1/news", params={"scope": "HIGH_IMPACT"}),
            "article": await client.get(f"/api/v1/news/{result.article_id}"),
            "alerts": await client.get("/api/v1/news/alerts"),
            "capability": await client.get("/api/v1/news/capabilities"),
        }
        missing_watchlist = await client.get("/api/v1/news", params={"scope": "WATCHLIST"})
        before_publication = await client.get(
            "/api/v1/news",
            params={"as_of": (published_at - timedelta(minutes=1)).isoformat()},
        )
        before_receipt = await client.get(
            "/api/v1/news",
            params={"as_of": (received_at - timedelta(minutes=1)).isoformat()},
        )
        article_before_receipt = await client.get(
            f"/api/v1/news/{result.article_id}",
            params={"as_of": (received_at - timedelta(minutes=1)).isoformat()},
        )

    assert all(response.status_code == 200 for response in responses.values())
    assert responses["feed"].json()["total"] == 1
    assert responses["article"].json()["id"] == result.article_id
    assert "content_text" not in responses["article"].json()
    assert responses["alerts"].json()["alerts"]
    assert responses["capability"].json()["availability"] == "AVAILABLE"
    assert missing_watchlist.status_code == 422
    assert before_publication.json()["total"] == 0
    assert before_receipt.json()["total"] == 0
    assert article_before_receipt.status_code == 404


async def test_news_poll_isolates_invalid_article_records(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    market_provider = DemoMarketDataProvider()
    market = MarketStreamService(
        provider=market_provider,
        session_factory=session_factory,
        redis=None,
        quality_engine=DataQualityEngine(0.2),
        hub=WebSocketHub(),
        max_candle_limit=1000,
    )
    await market.initialize()
    now = datetime(2025, 1, 6, 23, 45, tzinfo=UTC)
    invalid = RawNewsArticle(
        provider_article_id="invalid",
        source="Official test",
        source_tier=NewsSourceTier.OFFICIAL,
        source_reference="official:invalid",
        title="Official invalid record",
        published_at=now,
        received_at=now,
        freshness=Freshness.HISTORICAL,
        quality=DataQuality.INVALID,
    )
    valid = invalid.model_copy(
        update={
            "provider_article_id": "valid",
            "title": "RBI monetary policy rate decision",
            "source_reference": "official:valid",
            "quality": DataQuality.VALID,
            "content_text": "Official policy content.",
        }
    )
    provider = AuthorizedFixtureNewsProvider([invalid, valid])
    news = NewsIntelligenceService(session_factory, provider)
    await news.initialize()
    results = await news.poll()
    assert len(results) == 1
    assert results[0].created
    async with session_factory() as session:
        health = await session.scalar(
            select(DataSourceHealth).where(DataSourceHealth.capability == "news")
        )
    assert health is not None
    assert health.details == {"received": 2, "accepted": 1, "rejected": 1}
