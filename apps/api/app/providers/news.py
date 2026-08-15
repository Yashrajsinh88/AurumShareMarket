from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime

from app.engines.gold.schemas import Availability
from app.engines.news.schemas import (
    NewsProviderCapability,
    NewsSourceTier,
    RawNewsArticle,
)
from app.schemas.common import DataQuality, Freshness


@dataclass(frozen=True, slots=True)
class NewsProviderDescriptor:
    name: str
    display_name: str
    source_tier: NewsSourceTier
    authorized: bool


class NewsProvider(ABC):
    descriptor: NewsProviderDescriptor

    @abstractmethod
    async def fetch_since(self, since: datetime | None, limit: int) -> list[RawNewsArticle]:
        raise NotImplementedError

    @abstractmethod
    def capability(self, as_of: datetime) -> NewsProviderCapability:
        raise NotImplementedError


class UnavailableNewsProvider(NewsProvider):
    descriptor = NewsProviderDescriptor(
        name="news_unconfigured",
        display_name="No authorized news provider",
        source_tier=NewsSourceTier.OFFICIAL,
        authorized=False,
    )

    async def fetch_since(self, since: datetime | None, limit: int) -> list[RawNewsArticle]:
        del since, limit
        return []

    def capability(self, as_of: datetime) -> NewsProviderCapability:
        normalized = as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=UTC)
        return NewsProviderCapability(
            availability=Availability.UNAVAILABLE,
            as_of=normalized,
            provider=None,
            source_tier=None,
            freshness=Freshness.UNAVAILABLE,
            quality=DataQuality.UNAVAILABLE,
            reason="No authorized official or licensed news provider is configured.",
        )


def build_news_provider(*, enabled: bool, provider_name: str | None) -> NewsProvider:
    if not enabled:
        return UnavailableNewsProvider()
    normalized = (provider_name or "").strip().casefold()
    raise RuntimeError(
        f"NEWS_PROVIDER_ENABLED=true but no authorized adapter is registered for {normalized!r}"
    )
