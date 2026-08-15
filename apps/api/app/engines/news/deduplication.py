from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
STOP_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "the",
    "to",
    "with",
}


def normalize_headline(value: str) -> str:
    tokens = [token for token in TOKEN_PATTERN.findall(value.casefold()) if token not in STOP_WORDS]
    return " ".join(tokens)


def canonicalize_source_reference(value: str) -> str:
    cleaned = value.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme.casefold() not in {"http", "https"} or not parsed.netloc:
        return cleaned
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if key.casefold() not in TRACKING_QUERY_KEYS
        and not key.casefold().startswith(TRACKING_QUERY_PREFIXES)
    ]
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit(
        (parsed.scheme.casefold(), parsed.netloc.casefold(), path, urlencode(query), "")
    )


def content_fingerprint(title: str, content_text: str | None) -> str:
    material = f"{normalize_headline(title)}\n{' '.join((content_text or '').split()).casefold()}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def headline_similarity(left: str, right: str) -> float:
    left_tokens = set(normalize_headline(left).split())
    right_tokens = set(normalize_headline(right).split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
