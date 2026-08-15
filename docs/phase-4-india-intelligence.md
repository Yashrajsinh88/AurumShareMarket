# Phase 4: India Intelligence

## Scope

Phase 4 composes the existing normalized market-data and deterministic structure layers into an India-specific intelligence state. It adds NIFTY and BANKNIFTY index context, a typed NSE demo universe, market breadth, sector rotation, stock relative strength, official-corporate-announcement boundaries, authenticated APIs, compact WebSocket updates, persistence, and an `/india` workstation.

It does not add setup scoring, recommendations, news sentiment, derivatives/OI, or an LLM. Those remain later phases.

## Universe and provenance

The bundled universe is deterministic historical demo data. Instruments carry explicit `market`, `asset_class`, `sector`, benchmark, sector-benchmark, and breadth-eligibility metadata. Demo values are synthetic replay fixtures for product verification; they are always labeled `demo` and `HISTORICAL` and are never presented as actual NSE observations.

The Phase 2 structure engine is initialized for XAUUSD and the two Phase 4 headline indices, NIFTY and BANKNIFTY. Sector indices and constituent equities retain normalized candle history for rotation, breadth, and relative-strength calculations, but do not allocate unused six-timeframe structure engines in this phase. This capability is explicit in instrument metadata and avoids unnecessary startup and persistence load.

A future authorized NSE adapter may populate the same contracts without changing breadth, rotation, relative-strength, state, API, or UI code. Missing constituents reduce coverage. The engine never scales partial counts to pretend it observed the full NIFTY 50.

## Breadth

Breadth uses only enabled `INDIA_EQUITY` constituents with a valid current price and previous close at or before the state timestamp. It calculates:

- advancers, decliners, and unchanged;
- advance/decline ratio when at least one decliner exists;
- percentage above 20-, 50-, and 200-day moving averages when enough daily history exists;
- new 52-week highs/lows only with at least 252 prior daily observations;
- up/down volume from the latest validated constituent bar, with the scope stated explicitly.

Coverage is always returned. Fewer than five valid constituents produces `INSUFFICIENT_COVERAGE` rather than a broad-market interpretation. Unavailable moving-average or high/low metrics remain `null` with names in `missing_metrics`.

## Sector rotation

Sector rotation uses configured Indian sector-index series and compares them with NIFTY. Its deterministic 0–100 strength score combines only available components:

- sector return;
- relative return versus NIFTY;
- constituent breadth;
- multi-lookback momentum;
- volume confirmation when comparable daily volume exists.

Weights are renormalized over available components. Every ranking exposes component scores and missing components. The score is a relative-strength ranking, not an outcome probability.

## Stock relative strength

Each eligible equity is compared with NIFTY and, where configured and available, its sector index over 1-, 5-, and 20-session lookbacks. Labels are `STRONG`, `NEUTRAL`, `WEAK`, or `UNAVAILABLE`. Missing sector benchmarks do not silently become neutral and do not improve the score.

## Corporate announcements and institutional flow

Corporate announcements are accepted only through an authorized provider/repository boundary. Records include symbol, company, title, category, published time, source reference, attachment reference when permitted, materiality, affected segments, provenance, freshness, and quality. No demo announcements or financial impact estimates are invented.

FII/DII flow is an explicit capability state. It remains `UNAVAILABLE` until an authorized source supplies it.

## Canonical India state

The versioned state contains:

- NIFTY and BANKNIFTY quote/change, structure, and regime context;
- stock-universe membership and coverage;
- breadth state;
- sector rankings;
- per-stock relative strength;
- corporate announcements;
- FII/DII capability state;
- freshness, quality, engine version, and limitations.

State calculations query observations at or before `as_of`; future quotes, candles, and announcements cannot leak backward. Current state is upserted rather than appended every replay tick. WebSocket payloads are compact.

## Contracts

Authenticated endpoints:

- `GET /api/v1/india/state`
- `GET /api/v1/india/indices`
- `GET /api/v1/india/universe`
- `GET /api/v1/india/breadth`
- `GET /api/v1/india/sectors`
- `GET /api/v1/india/relative-strength/{symbol}`
- `GET /api/v1/india/corporate-events`

Incremental events:

- `india.state.update`
- `india.breadth.update`
- `india.sector_rotation.update`

## Failure behavior

- Invalid, stale, or future observations are excluded.
- Insufficient history disables dependent metrics instead of filling zeroes.
- Missing official filings and FII/DII sources remain visibly unavailable.
- India calculation failures are logged and isolated from quote, chart, Gold, and structure delivery.
- Structural state continues to be calculated only by the Phase 2 engine.
