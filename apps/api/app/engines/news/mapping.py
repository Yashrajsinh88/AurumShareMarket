from __future__ import annotations

import re

from app.engines.news.schemas import (
    ExtractedNewsEntity,
    NewsAssetLink,
    NewsEntityType,
    NewsLinkType,
    NewsMappingMethod,
    RawNewsArticle,
    RegistryNewsEntity,
)

INSTITUTIONS: dict[str, str] = {
    "federal reserve": "FEDERAL_RESERVE",
    "reserve bank of india": "RBI",
    "rbi": "RBI",
    "securities and exchange board of india": "SEBI",
    "sebi": "SEBI",
    "national stock exchange": "NSE",
    "nse": "NSE",
    "bureau of labor statistics": "BLS",
    "us treasury": "US_TREASURY",
}
TOPICS: dict[str, str] = {
    "gold": "GOLD",
    "xauusd": "GOLD",
    "inflation": "INFLATION",
    "interest rate": "INTEREST_RATES",
    "monetary policy": "MONETARY_POLICY",
}


def _phrase_present(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase.casefold())}(?!\w)", text) is not None


def extract_and_map_entities(
    article: RawNewsArticle,
    registry: list[RegistryNewsEntity],
) -> tuple[list[ExtractedNewsEntity], list[NewsAssetLink]]:
    text = " ".join(
        value for value in (article.title, article.summary, article.content_text) if value
    ).casefold()
    entities: dict[tuple[NewsEntityType, str], ExtractedNewsEntity] = {}
    links: dict[tuple[NewsLinkType, str], NewsAssetLink] = {}

    for item in registry:
        symbol_match = _phrase_present(text, item.symbol)
        company_match = len(item.company) >= 4 and _phrase_present(text, item.company)
        if not symbol_match and not company_match:
            continue
        method = (
            NewsMappingMethod.EXPLICIT_SYMBOL if symbol_match else NewsMappingMethod.COMPANY_NAME
        )
        entity_type = NewsEntityType.INSTRUMENT if symbol_match else NewsEntityType.COMPANY
        entity_value = item.symbol if symbol_match else item.company
        entities[(entity_type, item.symbol)] = ExtractedNewsEntity(
            entity_type=entity_type,
            value=entity_value,
            normalized_value=item.symbol,
            extraction_method=method,
            confidence=100 if symbol_match else 94,
        )
        links[(NewsLinkType.INSTRUMENT, item.symbol)] = NewsAssetLink(
            link_type=NewsLinkType.INSTRUMENT,
            value=item.symbol,
            mapping_method=method,
            confidence=100 if symbol_match else 94,
        )
        if item.sector:
            links[(NewsLinkType.SECTOR, item.sector)] = NewsAssetLink(
                link_type=NewsLinkType.SECTOR,
                value=item.sector,
                mapping_method=method,
                confidence=90,
            )

    for phrase, normalized in INSTITUTIONS.items():
        if _phrase_present(text, phrase):
            entities[(NewsEntityType.INSTITUTION, normalized)] = ExtractedNewsEntity(
                entity_type=NewsEntityType.INSTITUTION,
                value=phrase,
                normalized_value=normalized,
                extraction_method=NewsMappingMethod.EXACT_KEYWORD,
                confidence=96,
            )
    for phrase, normalized in TOPICS.items():
        if _phrase_present(text, phrase):
            entities[(NewsEntityType.TOPIC, normalized)] = ExtractedNewsEntity(
                entity_type=NewsEntityType.TOPIC,
                value=phrase,
                normalized_value=normalized,
                extraction_method=NewsMappingMethod.EXACT_KEYWORD,
                confidence=92,
            )

    if any(key[1] == "GOLD" for key in entities):
        links[(NewsLinkType.INSTRUMENT, "XAUUSD")] = NewsAssetLink(
            link_type=NewsLinkType.INSTRUMENT,
            value="XAUUSD",
            mapping_method=NewsMappingMethod.EXACT_KEYWORD,
            confidence=96,
        )
    return list(entities.values()), list(links.values())
