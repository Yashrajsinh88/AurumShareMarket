# Aurum Intelligence architecture

## Scope and delivery boundary

Aurum Intelligence is a modular monolith with separately deployable web, API, worker, and scheduler processes sharing one domain model. Phase 1 establishes the runtime foundation, Phase 2 adds chronology-safe structure, Phase 3 composes canonical Gold intelligence, Phase 4 composes India intelligence, Phase 5 adds provenance-bearing news normalization, Phase 6 adds setup lifecycle/ranking, Phase 7 adds evidence-bounded move attribution, Phase 8 adds one tool-grounded analyst orchestrator, and Phase 9 adds production security and operational controls.

The backend is the source of truth. Browsers and language models never calculate or invent market facts.

## Runtime topology

```mermaid
flowchart LR
  Browser["Next.js browser client"] -->|HTTPS /api/v1| Nginx["Nginx edge"]
  Browser -->|WSS /ws/v1| Nginx
  Nginx --> Web["Next.js web process"]
  Nginx --> API["FastAPI modular monolith"]
  API --> PG[("PostgreSQL / optional TimescaleDB")]
  API --> Redis[("Redis cache, rate limits, pub/sub")]
  Worker["Celery worker"] --> PG
  Worker --> Redis
  Scheduler["Celery beat scheduler"] --> Redis
  Provider["Authorized provider adapters or demo replay"] --> Gateway["Ingestion gateway"]
  Gateway --> Quality["Data quality gate"]
  Quality --> API
```

Nginx presents a single origin. `/api/` and `/ws/` are sent to FastAPI; all other paths are sent to Next.js. This keeps secure cookies first-party and prevents provider credentials from reaching the browser.

## Module boundaries

- `apps/web`: App Router UI, query cache, incremental Lightweight Charts updates, reconnecting WebSocket client, and presentation-time timezone conversion.
- `apps/api/app/providers`: typed provider capabilities. No analysis service imports a concrete provider.
- `apps/api/app/services`: orchestration for authentication, registry, ingestion, persistence, cache, and stream publication.
- `apps/api/app/engines`: deterministic algorithms for market structure, Gold sessions/event mode, India breadth/rotation/relative strength, news normalization, setup scoring, and move-attribution ranking.
- `apps/api/app/ai`: Phase 8 intent routing, compact typed market tools, deterministic answer composition, optional authorized provider boundary, schema/citation validation, and versioning.
- `apps/api/app/observability`: Phase 9 readiness, bounded-cardinality metrics, runtime state, and operational versioning.
- `apps/api/app/workers`: Celery entry point and bounded background jobs.
- `packages/shared-types`: transport contracts consumed by the web application.
- `packages/ui`: reusable, non-domain presentation primitives.

## Ingestion and data flow

```mermaid
sequenceDiagram
  participant P as Provider adapter
  participant I as Ingestion service
  participant Q as Quality engine
  participant D as PostgreSQL
  participant R as Redis
  participant W as WebSocket hub
  participant U as Browser
  P->>I: ProviderQuote / ProviderCandle
  I->>I: Normalize timestamps, source, mode, latency
  I->>Q: Validate values, OHLC, order, duplicates, gaps
  alt Valid
    Q->>D: Append immutable observation
    Q->>R: Cache current quote/health
    Q->>W: Publish normalized event
    W->>U: quote.update / candle.update
  else Invalid or stale
    Q->>D: Record health state and reason
    Q->>W: data_health.update
  end
```

Every observation includes the source timestamp, receipt timestamp, measured latency, freshness, quality, and data mode. `DATA_MODE=demo` uses deterministic replay and always emits `HISTORICAL`; it never emits `LIVE`. `DATA_MODE=live` refuses to start market ingestion unless a configured live adapter is enabled.

## Phase 1 persistence model

Phase 1 creates the tables required for its working data path:

- `users`: normalized email, Argon2id password hash, role, active state, audit timestamps.
- `auth_sessions`: only SHA-256 refresh-token digests, rotation/revocation timestamps, expiry, and minimal client metadata.
- `instruments` and `instrument_metadata`: provider-independent identity and analysis metadata.
- `quotes` and `candles`: append-only observations with UTC timestamps and composite time-series indexes.
- `data_source_health`: latest source state, latency, failure counters, and diagnostic context.
- `audit_logs`: security-relevant actions without secrets.

Phase 4 adds current-state persistence for the canonical India market, observed-universe breadth, sector rotation, and equity relative-strength snapshots. Phase 5 adds normalized news articles, extracted entities, asset links, and impact alerts. Phase 6 persists candidates and lifecycle snapshots. Phase 7 persists complete attribution evidence snapshots. Phase 8 extends AI analysis records with user/question/provider/freshness context and persists every tool call. Phase 9 adds indexed request IDs and outcomes to redacted security audit events. Replay news queries require both `published_at` and `received_at` to be at or before the requested `as_of` time.

Later schema families remain separate: raw market/flow, macro/events/news, deterministic engine outputs, canonical market states, setup snapshots, AI audit records, and alerts. Alembic owns all schema changes. Timescale hypertables may be enabled in a later migration when the extension exists; all queries remain valid on standard PostgreSQL.

## Authentication and trust boundaries

Passwords are hashed with Argon2id. Short-lived signed access tokens and rotating refresh tokens are delivered in `HttpOnly`, `SameSite=Lax` cookies; refresh tokens are stored only as digests. State-changing authenticated endpoints require a double-submit CSRF token. Login and registration are rate-limited through Redis with a bounded in-process fallback. JWT secrets are required to differ from repository defaults outside development.

Phase 9 adds a global API limit, WebSocket connection/frame/subscription limits, bounded local limiter capacity, production-only HSTS and exact HTTPS origin validation, security-audit redaction, and authenticated metrics. Uvicorn—not application code—trusts forwarded client addresses, and only from its configured proxy boundary.

External market/news/filing text is untrusted data. Provider payloads pass validation before persistence. Phase 8 provider requests wrap retrieved text in inert data boundaries and tools expose only compact normalized, provenance-bearing values. Provider output is schema-validated, factual sections require known citation IDs, and deterministic market state cannot be overwritten by the provider.

Custom certificate trust is deployment material, not application source. Default images contain
only their platform public CA bundles. Inspected-network builds may mount a public custom root as a
BuildKit secret only while resolving dependencies. Runtime custom trust requires a separate,
operator-managed combined CA bundle mounted explicitly; TLS verification is never disabled.

## Failure behavior

- PostgreSQL is required for durable application startup.
- Redis degradation disables distributed cache/rate-limit coordination but preserves bounded local operation and reports `DEGRADED` health.
- A disconnected or stale provider changes health and freshness; no fallback can relabel demo, delayed, EOD, or historical values as live.
- Invalid symbols and unsupported provider capabilities return typed problem responses such as `UNAVAILABLE`, never fabricated fields.
- WebSocket clients reconnect with exponential backoff and ignore duplicate sequence numbers.
- Provider failures open bounded circuits and may fail over only to a capability-compatible provider in the same demo/live trust class. Stream transport failures reconnect from persisted cursors with bounded backoff.
- Missing macro, calendar, COMEX, corporate-announcement, FII/DII, news, or AI providers remain typed `UNAVAILABLE`; calculations never substitute generated values.

## Scaling path

The modular monolith can scale API and worker replicas. Redis pub/sub becomes the fan-out boundary when multiple API replicas are enabled. Provider adapters and deterministic engines remain ordinary Python modules until independently scaling them is justified by measured load. The current architecture deliberately does not implement future options, order-flow, crypto, forex, US equities, mobile, or brokerage execution.
