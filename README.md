# Aurum Intelligence

Production-oriented multi-asset market-intelligence foundation for Gold and Indian markets. The backend—not an LLM—is the source of truth. Phase 9 hardens the complete deterministic and tool-grounded platform for controlled production operation.

## Delivered in Phase 1

- pnpm-workspace monorepo with Next.js 16.3.1 App Router, TypeScript, Tailwind CSS, TanStack Query, and Lightweight Charts
- FastAPI, Pydantic, SQLAlchemy 2 async persistence, and Alembic migration
- Argon2id password hashing, short-lived JWT access cookies, rotating opaque refresh sessions, CSRF validation, roles, and auth rate limiting
- provider-neutral quote/candle/trades/depth/OI interface
- deterministic demo replay for XAUUSD, NIFTY, BANKNIFTY, and RELIANCE
- explicit source, source/receipt timestamps, latency, freshness, quality, and data-mode fields
- data-quality validation for invalid OHLC, non-positive values, duplicates, timestamp reversals, and configured spikes
- Redis current-quote cache, source-health persistence, authenticated WebSocket events, reconnect, and client-side duplicate suppression
- Dockerfiles for web/API/worker, Compose for PostgreSQL/Redis/services, and single-origin Nginx routing

## Delivered in Phase 2

- versioned `2.0.0` incremental engine for confirmed swings, internal/external structure, HH/HL/LH/LL/EQH/EQL, BOS, CHOCH, and ATR-normalized thresholds
- profile-specific Gold, India index, and India equity configuration across 5m, 15m, 1h, 4h, 1D, and 1W
- previous-day/week and session references, inferred structural-liquidity zones, sweeps, reclaim state, breakouts/breakdowns, failed breaks, retests, acceptance/rejection, and regime state
- explicit multi-timeframe hierarchy without percentage averaging
- versioned persistence and REST/WebSocket transport for structure, liquidity, breakout, regime, and normalized market-state snapshots
- chart overlays, market-state rail, multi-timeframe panel, event timeline, and developer event inspector while preserving all Phase 1 provenance labels
- replay-prefix equivalence, no-lookahead, deterministic, data-quality, performance, API/WebSocket pipeline, and frontend component tests

The exact algorithms, trust boundaries, and known limitations are documented in [docs/phase-2-market-structure.md](docs/phase-2-market-structure.md).

## Delivered in Phase 3

- a production-quality `/gold` workspace with canonical XAUUSD state, multi-timeframe structure, structural liquidity, breakout state, and provenance
- DST-aware Asia, London, and New York sessions with validated OHLC/ranges and chart overlays
- typed macro and economic-calendar boundaries that remain explicitly `UNAVAILABLE` when no authorized data is configured
- high-impact pre-event mode without forecasting release outcomes
- strict separation of inferred XAUUSD spot structural liquidity from licensed COMEX exchange data
- structured bull/bear/range/counter-thesis evidence labeled `DETERMINISTIC` and `AI UNAVAILABLE` until an actual model provider is configured
- versioned Gold persistence, authenticated REST APIs, compact WebSocket updates, migration coverage, and backend/frontend tests

See [docs/phase-3-gold-intelligence.md](docs/phase-3-gold-intelligence.md) for the exact contracts and limitations.

## Delivered in Phase 4

- a production-quality `/india` workspace with NIFTY and BANKNIFTY structure, regime, price change, provenance, and replay state
- a typed 12-stock demo universe with explicit benchmark, sector, coverage, freshness, and quality metadata
- deterministic breadth with coverage, advance/decline state, moving-average participation, 52-week metrics, and latest-validated-bar volume scope
- sector rotation across BANKS, IT, AUTO, PHARMA, and METAL using renormalized available-component scores that are explicitly not probabilities
- per-stock relative strength against NIFTY and configured sector benchmarks, without crossing into later-phase setup scoring
- authorized-source boundaries for corporate announcements and FII/DII flow that remain explicitly `UNAVAILABLE` rather than inventing events or flows
- versioned India persistence, seven authenticated REST endpoints, three compact WebSocket events, migration coverage, and backend/frontend tests

See [docs/phase-4-india-intelligence.md](docs/phase-4-india-intelligence.md) for algorithms, coverage rules, contracts, and limitations.

## Delivered in Phase 5

- a typed news-provider boundary with official, licensed, and supplemental source tiers that fails closed when no authorized adapter is configured
- normalized ingestion with canonical-reference, content-fingerprint, and near-headline deduplication
- deterministic entity extraction, instrument/sector mapping, event classification, evidence quality, materiality, importance, expiry, and time decay
- chronology-safe replay visibility based on both publication and receipt time, with post-event market-reaction measurement explicitly separated from causality
- high-impact alerts gated by materiality, importance, and evidence quality; no headline sentiment becomes a buy/sell signal
- versioned news/entity/asset-link/alert persistence, authenticated REST APIs, `news.event` WebSocket updates, and scheduled Celery polling
- a production-quality `/news` workspace with Gold, India, watchlist, macro, corporate, and high-impact filters plus explicit source capability state

See [docs/phase-5-news-intelligence.md](docs/phase-5-news-intelligence.md) for the full pipeline, contracts, trust boundaries, and limitations.

## Delivered in Phase 6

- a versioned deterministic setup engine for XAUUSD and the configured 12-stock NSE universe
- configurable Gold and India component weights, validated to total 100, with unavailable evidence contributing zero instead of being silently renormalized
- `READY`, `FORMING`, `WAIT`, `INVALIDATED`, and `EXPIRED` lifecycle state plus safe-by-default disabled action labels
- explicit confirmation, invalidation, structural reference levels, risks, counter-thesis, evidence completeness, and upstream engine versions
- deterministic ranking by lifecycle, Setup Quality, evidence completeness, and symbol; Setup Quality is never presented as outcome probability
- versioned candidate and snapshot persistence, authenticated feed/summary/detail/history APIs, compact WebSocket updates, and a scheduled Celery scan
- a production-quality `/scanner` workspace with Gold/India, lifecycle, and minimum-quality filters plus full weighted evidence inspection

See [docs/phase-6-setup-scanner.md](docs/phase-6-setup-scanner.md) and [docs/setup-scoring.md](docs/setup-scoring.md) for the runtime contract, algorithms, safety boundaries, and limitations.

## Delivered in Phase 7

- Gold, NIFTY, BANKNIFTY, and configured NSE-stock attribution across 15-minute, 1-hour, today, and week windows
- deterministic price/volume measurement and chronology-safe structure, liquidity, breakout, news, macro, breadth, sector, relative-strength, corporate, and flow evidence adapters
- ranked primary, supporting, technical-amplifier, flow, and conflicting evidence with a strict ban on causal overclaiming
- explicit weighted evidence completeness, confidence caps when no primary driver is supportable, and visible unavailable capabilities
- event timelines based on confirmation/receipt time, versioned persistence, authenticated APIs, and a production-quality `/why-moved` workspace

See [docs/phase-7-why-market-moved.md](docs/phase-7-why-market-moved.md), [docs/why-market-moved.md](docs/why-market-moved.md), and [docs/phase-1-6-audit.md](docs/phase-1-6-audit.md).

## Delivered in Phase 8

- one authenticated AI command-center orchestrator with deterministic intent/instrument routing and required backend tool calls before every answer
- structured `FACT`, `INFERENCE`, `SCENARIO`, and `UNKNOWN` sections with source references, freshness, quality, tool audit, counter-scenarios, and limitations
- market summaries, structure/liquidity/breakout explanations, breadth/sector context, setup discovery/detail, and why-moved evidence retrieval
- user-scoped analysis history plus persisted questions, normalized evidence snapshots, data freshness, provider status, results, and individual tool calls
- optional authorized structured-analysis gateway with schema/citation validation and safe deterministic fallback when unavailable or invalid
- authenticated, CSRF-protected, rate-limited `/api/v1/ai/chat` and `/api/v1/ai/analyze` endpoints plus the production-quality `/ai` workspace

See [docs/phase-8-ai-command-center.md](docs/phase-8-ai-command-center.md) and [docs/ai-behaviour.md](docs/ai-behaviour.md) for the tool, safety, provider, and audit contracts.

## Delivered in Phase 9

- dependency-aware liveness/readiness, authenticated runtime health, and bounded-cardinality Prometheus metrics
- Redis-coordinated API/auth/WebSocket limits with bounded process-local degradation and explicit rate-limit headers
- validated request IDs, direct-API body limits, production HSTS/CORS/host/AI-gateway configuration checks, and redacted security audit metadata
- provider circuit/failover orchestration that cannot cross the live/demo boundary, redundant AI gateway support, and supervised market-stream reconnects
- WebSocket connection/frame/subscription/idle limits plus browser heartbeat, jittered backoff, online recovery, and duplicate-sequence protection
- admin-only paginated security audit access, production operations UI, and Phase 9 audit migration
- reproducible asynchronous load gate, production Compose overlay, one-shot migrations, container hardening, bounded logs/resources, and hardened Nginx edge

See [docs/phase-9-production-hardening.md](docs/phase-9-production-hardening.md) and [docs/deployment.md](docs/deployment.md) for operational behavior and deployment requirements.

Demo values are historical fixtures. The UI always says `DEMO DATA` / `HISTORICAL`; it never says they are live.

## Phase 10 — alert center

The `/alerts` workspace unifies setup and news events with server-side filters, pagination,
shared acknowledgement/dismissal, provenance, and automatic refresh. Alert writes commit with
source records; concurrent retries are deduplicated. Actions require CSRF validation and retain
actor-attributed audits. Run `alembic upgrade head` for both alert migrations before startup.

See [the Phase 10 contract](docs/phase-10-alert-center.md) for retention, configuration,
delivery behavior, and remaining deployment checks.

## Installation with Docker

Prerequisites: Docker Engine with Docker Compose v2.

```bash
cp .env.example .env
```

Replace `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `JWT_SECRET` in `.env`, then:

```bash
docker compose up --build
```

Open `http://localhost:8080`, register an account with a password of at least 12 characters, and select a market card to switch the replay chart. The API applies migrations before serving traffic.

## Development without Docker

Run PostgreSQL 16 and Redis 7, export equivalent environment values, and set `AUTO_CREATE_SCHEMA=false` after applying migrations.

Backend (Python 3.12+):

```bash
cd apps/api
python -m venv .venv
.venv/Scripts/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

Frontend (Node 22 and pnpm 11):

```bash
pnpm install
pnpm --filter @aurum/web dev
```

Set `API_PROXY_TARGET=http://localhost:8000` for the Next.js development proxy. For a direct WebSocket development connection, set `NEXT_PUBLIC_WS_URL=ws://localhost:8000/ws/v1/markets`; the recommended Docker path uses Nginx and derives the same-origin URL automatically.

## Demo mode

`DATA_MODE=demo` selects `DemoMarketDataProvider`. It generates a deterministic replay from a fixed historical epoch. It intentionally returns `UNAVAILABLE` for trades, market depth, and open interest because no licensed fixture exists for those capabilities.

## Live mode and provider credentials

Phase 1 does not bundle or scrape an unlicensed market feed. `DATA_MODE=live` is fail-closed and never falls back to demo values. To activate live mode, implement and configure an authorized `MarketDataProvider`, then set `LIVE_PROVIDER_ENABLED=true` and `LIVE_PROVIDER_NAME` to that adapter.

The selected vendor will require backend-only credentials for:

- authorized XAUUSD spot quotes/candles;
- licensed CME/COMEX entitlements for futures volume, OI, trades, or depth;
- authorized NSE/broker data entitlements for Indian indices and equities.

Exact key names depend on the contracted provider. Secrets must be supplied through the deployment secret store and must never use a `NEXT_PUBLIC_` prefix.

## Database migrations

```bash
cd apps/api
alembic upgrade head
alembic downgrade -1
```

The first migration creates Phase 1 tables. Phase 2 adds deterministic structure tables. Phase 3 adds Gold context and state tables. Phase 4 adds India intelligence tables. Phase 5 adds news intelligence persistence. Phase 6 adds `setup_candidates` and `setup_snapshots`. Phase 7 adds `why_moved_snapshots`. Phase 8 expands the AI audit context, and Phase 9 adds indexed request/outcome metadata to security audit records.

## Testing and verification

Backend:

```bash
cd apps/api
ruff check .
ruff format --check .
mypy app
pytest
```

Frontend:

```bash
pnpm lint
pnpm typecheck
pnpm test -- --run
pnpm build
pnpm test:e2e
```

Unit tests enforce measured backend and frontend coverage floors. The Playwright smoke suite uses
the real application routes and requires a running deterministic-demo stack at
`E2E_BASE_URL` (default `http://127.0.0.1:8080`).

Local smoke-load gate after the API starts:

```bash
python scripts/load_test.py --requests 200 --concurrency 20
```

Set `AURUM_LOAD_EMAIL` and `AURUM_LOAD_PASSWORD` only in the process environment to include authenticated data-health reads. Credentials are never accepted as command-line arguments or printed.

Compose validation:

```bash
docker compose config
docker compose up --build
```

Production overlay validation and startup are documented in `docs/deployment.md`.

## Architecture

Read [docs/architecture.md](docs/architecture.md) for the runtime topology, trust boundaries, data flow, persistence design, failures, and scaling path. Supporting documents cover [data sources](docs/data-sources.md), [analysis engines](docs/analysis-engines.md), [AI behavior](docs/ai-behaviour.md), [Phase 8](docs/phase-8-ai-command-center.md), [Phase 9](docs/phase-9-production-hardening.md), [setup scoring](docs/setup-scoring.md), [move attribution](docs/why-market-moved.md), and [deployment](docs/deployment.md).

## Genuine current boundary

This repository implements Phase 9 production controls while preserving the historical-demo Gold, India, news, scanner, attribution, and AI workspaces. It does not execute trades, estimate success probability, use an LLM to infer market facts, claim correlation proves causality, or fabricate missing capabilities. No authorized AI, news, Gold flow, macro, economic-calendar, corporate-filings, FII/DII, adapter is bundled, so those inputs remain explicitly `UNAVAILABLE`. Without an AI provider, `/ai` returns audited deterministic synthesis and labels it accordingly. Credentialed live-provider acceptance, brokerage execution, outcome backtesting, multi-region orchestration, and exchange-scale capacity validation remain external integrations.

## Live market data integration

Twelve Data (XAU/USD) and Upstox (NSE) adapters are implemented, with validated bootstrap history, source timestamps, stale-data handling and isolated demo/live databases. The current local stack stays in demo mode until authorized credentials are configured. See [Phase 11 activation and limitations](docs/phase-11-live-data.md).
