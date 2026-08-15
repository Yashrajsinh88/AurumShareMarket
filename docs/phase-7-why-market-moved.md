# Phase 7 why-market-moved architecture

Phase 7 adds the versioned deterministic `7.0.0` attribution engine and the `/why-moved` workspace.

## Runtime composition

```text
Validated candles ───────────┐
Structure/liquidity/breakout ├─→ WhyMovedService → deterministic ranking
Gold macro/futures state ────┤                         ├─→ REST
India breadth/sector/RS ─────┤                         └─→ why_moved_snapshots
Time-bounded news/events ────┘
```

Attribution runs on user request because the requested instrument and window determine the evidence set. The browser listens for the selected instrument's candle updates and refreshes the active query without calculating any market fact client-side.

## API

- `GET /api/v1/why-moved` — supported instrument catalog.
- `GET /api/v1/why-moved/{symbol}?window=15m|1h|TODAY|WEEK` — complete attribution.
- Optional `as_of` is time-bounded for deterministic replay and testing.

Both endpoints require authentication. Unsupported instruments return 404; missing validated price coverage returns an explicit 503 rather than substituted data.

## Persistence

Migration `20260818_0007` creates `why_moved_snapshots`, uniquely keyed by instrument, window, observation timestamp, and engine version. Each record stores the ranked evidence, capabilities, chronology, limitations, upstream versions, and confidence inputs needed for auditability.

## Current provider limitations

The bundled environment has deterministic historical price/volume/structure, India breadth/sector/relative-strength state, and explicit provider capability states. It does not bundle authorized live news, Gold macro, COMEX flow/OI, FII/DII, or corporate-announcement adapters. Those missing inputs remain unavailable, prevent a fabricated primary driver, and reduce completeness exactly as designed.
