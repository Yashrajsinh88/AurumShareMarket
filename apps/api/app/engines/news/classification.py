from __future__ import annotations

from collections.abc import Iterable

from app.engines.gold.schemas import EvidenceQuality
from app.engines.news.schemas import (
    ExtractedNewsEntity,
    NewsCategory,
    NewsClassification,
    NewsMateriality,
    NewsSentiment,
    NewsSourceTier,
    RawNewsArticle,
)

CATEGORY_RULES: tuple[tuple[NewsCategory, frozenset[str]], ...] = (
    (
        NewsCategory.MONETARY_POLICY,
        frozenset(
            {
                "interest rate",
                "policy rate",
                "rate decision",
                "monetary policy",
                "fomc",
                "repo rate",
            }
        ),
    ),
    (
        NewsCategory.INFLATION,
        frozenset({"inflation", "consumer price", "cpi", "producer price", "ppi"}),
    ),
    (
        NewsCategory.LABOR,
        frozenset(
            {"payroll", "employment", "unemployment", "jobless", "labor market", "labour market"}
        ),
    ),
    (
        NewsCategory.GEOPOLITICS,
        frozenset({"war", "sanction", "missile", "ceasefire", "geopolitical", "border conflict"}),
    ),
    (
        NewsCategory.EARNINGS,
        frozenset({"earnings", "quarterly result", "quarterly profit", "net profit", "revenue"}),
    ),
    (NewsCategory.GUIDANCE, frozenset({"guidance", "outlook", "forecast revised"})),
    (
        NewsCategory.ORDER_WIN,
        frozenset({"order win", "awarded contract", "wins order", "contract awarded"}),
    ),
    (
        NewsCategory.CONTRACT_LOSS,
        frozenset({"contract loss", "contract cancelled", "loses contract"}),
    ),
    (
        NewsCategory.MERGERS_ACQUISITIONS,
        frozenset({"acquisition", "merger", "takeover", "acquires", "stake purchase"}),
    ),
    (
        NewsCategory.CAPEX,
        frozenset({"capital expenditure", "capex", "new plant", "capacity expansion"}),
    ),
    (
        NewsCategory.MANAGEMENT_CHANGE,
        frozenset({"chief executive", "ceo resign", "managing director", "management change"}),
    ),
    (NewsCategory.DIVIDEND, frozenset({"dividend", "special dividend"})),
    (NewsCategory.BUYBACK, frozenset({"buyback", "share repurchase"})),
    (NewsCategory.STOCK_SPLIT, frozenset({"stock split", "share split"})),
    (
        NewsCategory.FUND_RAISE,
        frozenset(
            {"fund raise", "fundraising", "qualified institutional placement", "rights issue"}
        ),
    ),
    (
        NewsCategory.CREDIT_RATING,
        frozenset({"credit rating", "rating upgrade", "rating downgrade"}),
    ),
    (NewsCategory.DEBT, frozenset({"debt", "bond issue", "debenture", "loan facility"})),
    (
        NewsCategory.REGULATORY_ACTION,
        frozenset(
            {"regulatory action", "penalty", "show cause", "sebi order", "enforcement action"}
        ),
    ),
    (NewsCategory.LEGAL, frozenset({"lawsuit", "court order", "litigation", "tribunal"})),
    (
        NewsCategory.PRODUCT,
        frozenset({"product launch", "launches product", "regulatory approval"}),
    ),
    (NewsCategory.SECTOR, frozenset({"sector", "industry-wide", "industry body"})),
    (
        NewsCategory.MACRO,
        frozenset({"gdp", "trade balance", "fiscal", "treasury yield", "economic growth"}),
    ),
)

POSITIVE_TERMS = frozenset(
    {
        "beats",
        "growth",
        "improves",
        "raises guidance",
        "record profit",
        "upgrade",
        "wins",
        "approval",
    }
)
NEGATIVE_TERMS = frozenset(
    {"misses", "decline", "cuts guidance", "loss", "downgrade", "penalty", "resigns", "default"}
)

HIGH_MATERIALITY = {
    NewsCategory.MONETARY_POLICY,
    NewsCategory.INFLATION,
    NewsCategory.LABOR,
    NewsCategory.GEOPOLITICS,
    NewsCategory.EARNINGS,
    NewsCategory.GUIDANCE,
    NewsCategory.MERGERS_ACQUISITIONS,
    NewsCategory.REGULATORY_ACTION,
}
MEDIUM_MATERIALITY = {
    NewsCategory.ORDER_WIN,
    NewsCategory.CONTRACT_LOSS,
    NewsCategory.CAPEX,
    NewsCategory.MANAGEMENT_CHANGE,
    NewsCategory.DIVIDEND,
    NewsCategory.BUYBACK,
    NewsCategory.FUND_RAISE,
    NewsCategory.DEBT,
    NewsCategory.CREDIT_RATING,
    NewsCategory.LEGAL,
}


def _contains_any(text: str, candidates: Iterable[str]) -> bool:
    return any(candidate in text for candidate in candidates)


def classify_news(
    article: RawNewsArticle,
    entities: list[ExtractedNewsEntity],
) -> NewsClassification:
    text = " ".join(
        value for value in (article.title, article.summary, article.content_text) if value
    ).casefold()
    category = next(
        (candidate for candidate, keywords in CATEGORY_RULES if _contains_any(text, keywords)),
        NewsCategory.OTHER,
    )
    positive = _contains_any(text, POSITIVE_TERMS)
    negative = _contains_any(text, NEGATIVE_TERMS)
    sentiment = (
        NewsSentiment.MIXED
        if positive and negative
        else NewsSentiment.POSITIVE
        if positive
        else NewsSentiment.NEGATIVE
        if negative
        else NewsSentiment.NEUTRAL
    )
    materiality = (
        NewsMateriality.HIGH
        if category in HIGH_MATERIALITY
        else NewsMateriality.MEDIUM
        if category in MEDIUM_MATERIALITY
        else NewsMateriality.LOW
        if category is not NewsCategory.OTHER
        else NewsMateriality.UNKNOWN
    )
    evidence_quality = (
        EvidenceQuality.HIGH
        if article.source_tier is NewsSourceTier.OFFICIAL and article.content_text
        else EvidenceQuality.MEDIUM
        if article.source_tier in {NewsSourceTier.OFFICIAL, NewsSourceTier.LICENSED}
        else EvidenceQuality.LOW
    )
    importance = {
        NewsMateriality.HIGH: 78,
        NewsMateriality.MEDIUM: 58,
        NewsMateriality.LOW: 34,
        NewsMateriality.UNKNOWN: 20,
    }[materiality]
    if article.source_tier is NewsSourceTier.OFFICIAL:
        importance += 8
    elif article.source_tier is NewsSourceTier.SUPPLEMENTAL:
        importance -= 8
    if entities:
        importance += min(6, len(entities) * 2)
    if article.content_text:
        importance += 3
    rationale = [f"CATEGORY_{category.value}", f"SOURCE_{article.source_tier.value}"]
    if entities:
        rationale.append("EXPLICIT_ENTITY_MATCH")
    if article.content_text:
        rationale.append("LICENSED_CONTENT_AVAILABLE")
    return NewsClassification(
        category=category,
        sentiment=sentiment,
        materiality=materiality,
        evidence_quality=evidence_quality,
        importance=max(0, min(100, importance)),
        rationale_codes=rationale,
    )
