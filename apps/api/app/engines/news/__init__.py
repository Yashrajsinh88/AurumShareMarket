from app.engines.news.classification import classify_news
from app.engines.news.deduplication import (
    canonicalize_source_reference,
    content_fingerprint,
    headline_similarity,
    normalize_headline,
)
from app.engines.news.mapping import extract_and_map_entities
from app.engines.news.time_decay import article_expiry, decayed_importance
from app.engines.news.version import NEWS_INTELLIGENCE_ENGINE_VERSION

__all__ = [
    "NEWS_INTELLIGENCE_ENGINE_VERSION",
    "article_expiry",
    "canonicalize_source_reference",
    "classify_news",
    "content_fingerprint",
    "decayed_importance",
    "extract_and_map_entities",
    "headline_similarity",
    "normalize_headline",
]
