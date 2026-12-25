# Phase 13 — forward NIFTY option-chain capture

The live-only recorder uses the existing private Upstox token and configured NIFTY index instrument key. Celery Beat schedules one attempt every 60 seconds by default. It checks the NFO exchange status and only records during the 09:15–15:30 IST research window on weekdays. Exchange holidays are skipped when Upstox reports closed. No order is placed.

Each successful batch stores the current-week expiry, underlying key, local receipt time, near-ATM strikes, and both CE/PE contract keys. For each usable quote it stores bid/ask price and quantity, spot, LTP, volume, OI, delta, and IV when supplied. Crossed, empty, or malformed bid/ask quotes are excluded and counted. A wrong underlying, mixed expiry, duplicate contract, or empty usable chain fails the batch without partial database writes.

The REST [option-chain endpoint](https://upstox.com/developer/api-documentation/get-pc-option-chain/) does **not** supply a per-contract exchange quote timestamp. The database marks quote time UNVERIFIED and records only when the response was received. These snapshots are research observations, not guaranteed executable fills. Later paper-trade work must account for this limitation or use the [V3 market feed](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/) with timestamped updates.

An authenticated GET /api/v1/options/capture-status shows whether capture is disabled, has no snapshots, is recent, or is stale; it also reports latest expiry and saved/skipped counts without exposing the token. Closed-market snapshots remain stale.

Configuration in .env.live:

    OPTION_CAPTURE_ENABLED=true
    OPTION_CAPTURE_INTERVAL_SECONDS=60
    OPTION_CAPTURE_STRIKES_EACH_SIDE=15

The local live Compose project uses the separate database and volumes. Historical expired option candles are still unavailable on the free Upstox plan; [that endpoint requires Plus](https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/). Data collection starts on the next open session and cannot recreate missing past intraday bid/ask data.

Validation on 12 December 2026: the authorized NFO status probe returned closed and the option-chain endpoint returned zero rows, so no live quote was saved. The live Docker database was backed up and migrated to `20261212_0012`. API, worker, scheduler, web, PostgreSQL, and Redis are running; the API readiness endpoint returns HTTP 200. The scheduler has the recorder enabled, and a manual Saturday invocation correctly skipped capture outside the session. Five focused tests cover quote persistence, bad quote exclusion, wrong underlying rejection, closed-session skipping, and negative put delta.

