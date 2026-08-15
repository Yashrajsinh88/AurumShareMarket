# Phase 5: News Intelligence

## Scope

Phase 5 adds a provider-neutral, provenance-preserving news pipeline and a `/news` workstation. It normalizes authorized source records, rejects malformed observations, deduplicates repeated stories, extracts deterministic entities, maps instruments and sectors, classifies events and impact, checks measurable market reaction, persists alerts, exposes authenticated APIs, and publishes compact `news.event` updates.

It does not scrape unlicensed publishers, seed plausible headlines, summarize copyrighted articles, convert headline sentiment into a trade recommendation, explain why a market moved, score setups, or call an LLM. Those boundaries remain later phases.

## Source hierarchy and availability

Providers declare one source tier:

1. `OFFICIAL`: central banks, statistical agencies, regulators, exchanges, issuers, and regulatory filings.
2. `LICENSED`: contracted professional financial-news feeds.
3. `SUPPLEMENTAL`: configured trusted publishers whose licensing permits ingestion.

Each raw article requires a stable provider identifier, source name, source reference, title, publication timestamp, receipt timestamp, language, freshness, quality, and optional licensed text. The public API never exposes stored full article text. Source HTML and article text are untrusted data and are never treated as instructions.

No authorized provider is bundled. Demo mode returns an explicit `UNAVAILABLE` capability with an empty feed and never generates fake headlines. Tests use isolated provider fixtures to exercise the production pipeline.

## Pipeline

```text
authorized provider record
        |
        v
schema and timestamp validation
        |
        v
canonical source reference + content fingerprint
        |
        v
provider/content/headline deduplication
        |
        v
deterministic entity extraction
        |
        v
registry-backed asset and sector mapping
        |
        v
event, sentiment, materiality, evidence, importance
        |
        v
time-decay state + candle-based reaction check
        |
        v
persistence + optional high-impact alert + news.event
```

## Deduplication

Idempotency is enforced by `(provider_article_id, source)`. Canonical source references remove tracking parameters before comparison. A SHA-256 fingerprint covers normalized title and licensed text. Near-duplicate headlines published within 24 hours use token Jaccard similarity; the threshold is deliberately high so unrelated updates are not collapsed. Duplicates return the existing article identifier and do not create another alert or WebSocket event.

## Entity, asset, and sector mapping

Entity extraction is deterministic and registry-backed. It recognizes exact instrument symbols, configured company names, configured sectors, and a small versioned dictionary of policy institutions and macro concepts. Word boundaries prevent substring matches. Provider-supplied entity hints are treated as untrusted candidate data and must still normalize through known entity types.

Asset mapping never asks an LLM to infer symbols. Explicit registry symbols and company names map directly. Gold-specific terms map to XAUUSD. NIFTY/BANKNIFTY terms map only to their corresponding indices. Broad policy terms may classify an article as macro without asserting an affected instrument when the relationship is ambiguous.

## Classification and impact

The deterministic classifier emits one primary event category from the Phase 5 taxonomy, headline sentiment, materiality, affected assets and sectors, evidence quality, and a 0–100 importance score. Importance is a prioritization score, not a probability and not a prediction of direction.

Positive or negative headline language never becomes `BUY` or `SELL`. Materiality depends on event class, source tier, explicit entities, and corroborating content availability. Missing evidence reduces evidence quality and importance.

Importance decays from the article's actual publication time using category/materiality-specific half-lives. The original score remains stored for auditability; APIs return both original and current decayed importance.

## Market reaction

Reaction checks use only validated candles for explicitly affected assets, with timestamps at or after publication and at or before the requested `as_of`. A reaction is available only when both a pre-event baseline and a post-event candle exist inside the configured window. Price movement and volume ratio remain `null` when inputs are missing. `market_reaction_confirmed` means a configured measurable move followed the article; it does not establish causation.

## Impact alerts

An alert is created only for a newly persisted article with `HIGH` materiality, importance at or above the configured threshold, and at least `MEDIUM` evidence quality. Alerts are idempotent per article, alert type, and affected instrument. They carry the article identifier, severity, timestamps, provenance-bearing payload, and status. No alert contains a trade instruction.

## Persistence

Phase 5 adds:

- `news_articles`: normalized source record, classification, fingerprint, timestamps, freshness, quality, and untrusted licensed text when supplied;
- `news_entities`: normalized extracted entities with method and confidence;
- `news_asset_links`: explicit instrument/sector mapping with method and confidence;
- `alerts`: idempotent Phase 5 impact alerts with structured payload.

All records use UTC. Provider identity, content hash, engine version, and classification metadata remain queryable for audit and replay.

## Contracts

Authenticated endpoints:

- `GET /api/v1/news`
- `GET /api/v1/news/{article_id}`
- `GET /api/v1/news/alerts`
- `GET /api/v1/news/capabilities`

Feed filters cover Gold, India, Macro, Corporate, High Impact, explicit assets, and categories. A watchlist filter is accepted only when explicit symbols are supplied; no server-side watchlist is fabricated.

Incremental transport:

- `news.event`

The WebSocket hub owns a single monotonic sequence across market and news publishers so the browser's duplicate/out-of-order guard cannot discard valid cross-domain events.

## Worker and failure behavior

Celery polls configured providers on a bounded schedule. A provider failure updates source health and preserves the last valid stored articles; it does not relabel stale data as live. Invalid articles are rejected before persistence. One malformed provider record does not stop processing of other records in the batch.

When no provider is configured, the task records `UNAVAILABLE` health and exits successfully. When Redis or the worker is unavailable, read APIs continue from PostgreSQL while source health exposes the degradation.

## Security and content handling

- Article text, source pages, filings, and attachments are untrusted data.
- No content is executed, rendered as HTML, or interpolated into system instructions.
- The API exposes normalized fields and short provider-supplied summaries only when licensing permits; full text remains backend-only.
- Source references are validated HTTP(S) URLs or stable non-URL official references.
- Query filters are typed and bounded; SQLAlchemy parameters prevent SQL injection.
- Provider credentials remain backend-only and never use `NEXT_PUBLIC_` variables.

## Known limitations

- No authorized live news provider is bundled.
- Dictionary extraction is intentionally conservative and does not claim general NLP coverage.
- Market reaction is correlation in a bounded window, not causal attribution.
- Cross-source near-duplicate detection is lexical and may preserve differently worded reports of the same event.
- Attachment parsing, multilingual NLP, why-market-moved attribution, setup scoring, and AI summaries remain later work.
