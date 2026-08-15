from __future__ import annotations

from datetime import datetime
from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.dependencies import get_current_user
from app.engines.news.schemas import (
    NewsAlertFeed,
    NewsArticle,
    NewsCategory,
    NewsFeed,
    NewsMateriality,
    NewsProviderCapability,
)
from app.models.user import User
from app.services.news import NewsIntelligenceService

router = APIRouter(prefix="/news", tags=["news intelligence"])
NewsScope = Literal["ALL", "GOLD", "INDIA", "WATCHLIST", "MACRO", "CORPORATE", "HIGH_IMPACT"]


def _service(request: Request) -> NewsIntelligenceService:
    return cast(NewsIntelligenceService, request.app.state.news_intelligence_service)


def _assets(value: str | None) -> list[str]:
    if not value:
        return []
    return list(dict.fromkeys(item.strip().upper() for item in value.split(",") if item.strip()))


@router.get("", response_model=NewsFeed)
async def feed(
    request: Request,
    scope: NewsScope = "ALL",
    category: NewsCategory | None = None,
    materiality: NewsMateriality | None = None,
    assets: str | None = Query(default=None, max_length=512),
    as_of: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    _user: User = Depends(get_current_user),
) -> NewsFeed:
    normalized_assets = _assets(assets)
    if scope == "WATCHLIST" and not normalized_assets:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="WATCHLIST news requires explicit comma-separated assets.",
        )
    return await _service(request).feed(
        as_of=as_of,
        scope=scope,
        category=category,
        materiality=materiality,
        assets=normalized_assets,
        limit=limit,
    )


@router.get("/alerts", response_model=NewsAlertFeed)
async def alerts(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    _user: User = Depends(get_current_user),
) -> NewsAlertFeed:
    return await _service(request).alerts(limit)


@router.get("/capabilities", response_model=NewsProviderCapability)
async def capabilities(
    request: Request,
    _user: User = Depends(get_current_user),
) -> NewsProviderCapability:
    return _service(request).capability()


@router.get("/{article_id}", response_model=NewsArticle)
async def article(
    article_id: UUID,
    request: Request,
    as_of: datetime | None = None,
    _user: User = Depends(get_current_user),
) -> NewsArticle:
    try:
        return await _service(request).article(article_id, as_of)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="News article not found at the requested timestamp.",
        ) from exc
