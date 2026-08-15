from __future__ import annotations

import math
from datetime import datetime, timedelta

from app.engines.news.schemas import NewsCategory, NewsMateriality

HALF_LIFE_HOURS: dict[NewsMateriality, float] = {
    NewsMateriality.HIGH: 48.0,
    NewsMateriality.MEDIUM: 24.0,
    NewsMateriality.LOW: 12.0,
    NewsMateriality.UNKNOWN: 8.0,
}
PERSISTENT_CATEGORIES = {
    NewsCategory.EARNINGS,
    NewsCategory.GUIDANCE,
    NewsCategory.MERGERS_ACQUISITIONS,
    NewsCategory.REGULATORY_ACTION,
}


def article_expiry(
    published_at: datetime,
    materiality: NewsMateriality,
    category: NewsCategory,
) -> datetime:
    half_life = HALF_LIFE_HOURS[materiality]
    if category in PERSISTENT_CATEGORIES:
        half_life *= 1.5
    return published_at + timedelta(hours=half_life * 4)


def decayed_importance(
    original_importance: int,
    published_at: datetime,
    as_of: datetime,
    materiality: NewsMateriality,
    category: NewsCategory,
) -> int:
    if as_of <= published_at:
        return original_importance
    age_hours = (as_of - published_at).total_seconds() / 3600
    half_life = HALF_LIFE_HOURS[materiality]
    if category in PERSISTENT_CATEGORIES:
        half_life *= 1.5
    value = original_importance * math.pow(0.5, age_hours / half_life)
    return max(0, min(100, round(value)))
