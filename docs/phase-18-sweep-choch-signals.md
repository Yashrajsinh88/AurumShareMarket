# Sweep + CHOCH: signal phase

Implemented on 18 December 2026. Research only. This phase adds a read-only signal
engine and authenticated endpoint; it does not execute or record paper trades.

## Endpoint

`GET /api/v1/options/sweep-signal?day=2026-12-18`

Requires an authenticated user and live data mode. Omitting `day` evaluates today
in Asia/Kolkata. Future dates are rejected. The endpoint reads stored Upstox NIFTY
5-minute candles only; it does not fetch missing candles or fall back to demo.

The response contains status/reason, evaluation time, previous session/date/levels,
last completed candle time, first missing/invalid candle time and the first signal,
if present. The signal includes CE/PE direction, sweep and confirmation times,
reference spot close, confirmed structure level, ATR, spot stop and target.
`execution_status=NOT_EXECUTED` is explicit. The reference close is not an option
entry fill; no quantity, premium, profitability probability or P&L is invented.

## Frozen rules

- Previous regular session high/low, requiring all 75 five-minute bars from 09:15
  through 15:25 IST. Missing or shortened sessions invalidate those levels; the
  engine never substitutes an older complete session.
- Sweep candles have indices 14..57 from the 09:15 start. A low sweep requires
  `low < PDL < close < PDH`; a high sweep requires `high > PDH > close > PDL`.
- Use the latest strict two-left/two-right pivot confirmed before the sweep bar:
  a swing high for a CE candidate, a swing low for a PE candidate.
- Confirm with a close through that pivot in the next 1..3 bars, no later than
  the 14:05 candle close. The earliest confirmation wins; equal times prefer the
  older sweep. At most one signal per session.
- ATR is the arithmetic mean of the last 14 true ranges through confirmation,
  matching the existing research. Stop is one ATR from confirmation close;
  target is 1.5 ATR, mirrored for PE. No parameter tuning was performed.
- Only completed candles may participate. Missing, duplicate, non-positive,
  non-finite or inconsistent OHLC breaks the usable prefix. A gap after an
  already confirmed signal preserves that signal for inspection while reporting
  `DATA_GAP`; this is not permission to enter a paper trade.

## Calendar and data limits

The service uses the repository's verified 2026 closure list and regular weekdays.
Other years, including a required previous session outside 2026, are explicitly
`CALENDAR_UNVERIFIED`. Unlisted holidays/special closures are conservatively treated
as missing data. Special shortened or weekend sessions are not supported here.

The database query accepts only `source=upstox`, `data_mode=live`, `quality=VALID`,
`timeframe=5m`, and records received by evaluation time. It does not repair or
impute missing bars. Database candles can be updated by ingestion: this endpoint
is a current snapshot, not an immutable forward-test journal or proof of what was
known at an earlier historical time.

## Validation

- 27 new tests cover mirrored CE/PE rules, ATR and levels, earliest confirmation,
  pivot confirmation, the three-bar window, cutoff, unfinished candles, future
  invariance, holidays, missing previous sessions, corrupt data, SQL provenance
  filtering and endpoint guards.
- Sweep + existing ORB + strategy research regression selection: **44 passed**.
- Backend-wide Ruff lint: passed. Formatting: **206 files passed**. Strict mypy:
  **192 source files passed**.
- Existing full baseline suite: 181 tests collected, 49 recorded passes before
  interruption during the slow existing market-structure/AI replay tests. A
  45-second diagnostic stack identified `evaluate_breakouts` during stream
  initialization. No full-suite or coverage-threshold pass is claimed. The 78%
  coverage requirement is unchanged; focused regressions were run without coverage.
- Offline parity against the frozen research implementation on the previously
  downloaded TradeMarkk NIFTY series: 57 eligible sessions in Octâ€“Dec 2024,
  **15 matching signals**, **4,275 matching prefixes**, zero mismatches. Times,
  sides and reference closes match; ATR/levels agree within 1e-8 index points.
  This is implementation validation, not a new independent profitability result.
- Input parquet SHA256:
  `613864738250107807354c17c7092986960220ac3062b830c65cc5f9ec16fcf7`.
  Runner and report: `D:/TredingAgents/sweep-phase/check_historical_parity.py` and
  `historical-parity.json`. Baseline and full check logs are in the same directory.
- Docker was unavailable at verification (`dockerDesktopLinuxEngine` pipe missing).
  No running API, current Upstox data or live forward execution was verified.

Run the focused tests from `apps/api`:

```powershell
.\.venv\Scripts\python.exe -m pytest app/tests/test_sweep_signal.py app/tests/test_orb_paper.py app/tests/test_strategy_research.py -q --no-cov
```

## Original journal proposal (approved 21 December 2026)

The user requires approval before database changes. No migration, table, dependency
or worker schedule was changed in this phase. A dedicated append-only Sweep journal
is proposed, separate from the ORB journal, preserving:

- Strategy version, session and immutable confirmed signal/input fingerprint.
- First-observed timestamp, input provenance and data quality.
- Contract, expiry, verified lot size, entry/exit capture references and fill times.
- Transition reason, costs, gross/net result and idempotency key.

Before enabling execution replay, verify lot size from contract metadata, preserve
the research's minute-level stop/target and 15:25 exit semantics, and freeze actual
recorded asks/bids. Existing ORB replay uses different exit timing and must not be
relabelled as this strategy. Record missing/stale quotes as skipped or unresolved;
REST snapshot observation time is not verified exchange quote time. Do not assume
â‚¹40 brokerage includes taxes or additional slippage. No orders will be placed.


## Automatic paper journal — implemented 21 December 2026

The user approved the new table and Docker deployment. Migration
`20261218_0014` creates `sweep_paper_log`; existing ORB records are unchanged.
`options.sweep_journal` runs at the configured option-capture interval when live
mode and capture are enabled, weekdays 09:15–16:00 IST. Existing calendar and
completed-candle guards still apply. No order API is called.

Each session has immutable, sequential JSON records with a unique database
constraint on `(session, sequence)`. Redis prevents overlapping worker jobs;
sequence uniqueness rejects concurrent/retried writes. Previously recorded signals,
contract metadata, fills, evaluated minute bars and results are never updated by
this feature. Restarted workers resume the latest state. Missed prior-session
positions become unresolved, without applying next-day prices.

### Execution and P&L

- First confirmation is frozen once observed. Discovering it more than two minutes
  late records `SKIPPED`; historical backfill does not create retrospective fills.
- One lot, ATM strike based on signal close (50-point rounding, ties up), nearest
  available unexpired contract. Actual lot size is read from Upstox contract
  metadata, never assumed from the current index level or a historical lot size.
- Entry uses a recorded ask with sufficient displayed quantity, after signal and
  metadata observation. Exit uses the same contract's recorded bid with sufficient
  quantity, after the exit decision was observed. These are simulated fills and
  do not guarantee actual execution or queue priority. Exchange quote timestamps
  remain unverified for the REST chain.
- Completed one-minute NIFTY bars evaluate the frozen spot stop and target. Stop
  wins if both are touched. On a partial entry minute, stop treatment is conservative
  and target is suppressed. The decision bar and consumed minutes are retained.
- Session exit decision is 15:25 IST. Missing quotes past the two-minute window,
  invalid candles and persistent minute gaps become skipped/unresolved; no fake
  fill or overnight price substitution is made.
- `gross_pnl` is actual simulated option-premium difference times verified units.
  `after_brokerage_pnl` subtracts ₹20 buy and ₹20 sell. `net_pnl` stays null because
  taxes and additional slippage have not been modelled. Bid/ask spread is included.
- Open trade marks use a recent same-contract bid (at most two minutes old).
  `unrealized_gross_pnl` and `unrealized_after_brokerage_pnl` disappear when no usable
  recent bid is available. These are hypothetical liquidation values, not realized P&L.

Authenticated API: `GET /api/v1/options/sweep-paper/history?day=2026-12-21`.
It returns append-only records, newest first, with `limit` bounded to 1..500.
This phase adds backend tracking; no new dashboard panel was added.

Upstox contract reference: https://upstox.com/developer/api-documentation/get-option-contracts/
The adapter resolves a concrete expiry date before requesting the chain.

### Verified results and limitations

- **67 affected regressions passed**, including worker-to-database transitions,
  retries, immutable earlier records, late-signal rejection, no backdated fills,
  same-contract bid/ask execution, stale marks, missed-session recovery and mocked
  provider HTTP. Synthetic prices exist only in tests.
- Backend Ruff passed; 209 files passed format checks; mypy passed 194 source files.
- Full pytest was attempted with the unchanged 78% coverage threshold. Existing
  market-structure replay remained very slow; diagnostic stacks were captured and
  the run was interrupted. Full-suite/coverage success is **not** claimed.
- Docker Desktop started. The live database migrated from `0013` to `0014`.
  API readiness returned 200; unauthenticated journal access returned 401;
  scheduler registration and an actual Celery task were checked. At the after-hours
  check, that task correctly returned `outside_journal_window`.
- Upstox token and contract/history APIs responded successfully: 1,898 contract
  records and 225 completed 5-minute candles. 225 missing real candles were inserted
  without overwriting existing records. The previous session became 18 December.
- Today's newly discovered historical signal was recorded as `SKIPPED` because it
  was observed after the entry window. No actual paper entry or realized P&L is
  claimed from that check. Market-hours forward fills still need observation.
- Standard image rebuilding encountered a pre-existing unpinned dependency resolver
  conflict involving Celery/click-repl. Deployment preserved the successful images'
  dependency sets (`pip check`: no broken requirements) and overlaid final application
  code using the recipes in `D:/TredingAgents/sweep-journal/Dockerfile.api` and
  `Dockerfile.worker`. No dependency declarations were added or changed. The normal
  build resolver issue remains to be fixed separately.
- Logs, runtime probes and the real-data backfill script are stored in
  `D:/TredingAgents/sweep-journal/`. No credentials were printed or committed.

The worker shares the existing task queue; excessive queue/feed delay results in
skips or unresolved results, not an assumption of timely fills. Unknown calendar
years/sessions remain blocked by the signal engine. This implementation does not
establish a trading edge or promise profitable live trading.


## Journal dashboard (22 December 2026)

The NIFTY workspace (`/nifty`) and Strategies → NIFTY Sweep (`/strategies`)
now show the automatic Sweep + CHOCH paper journal. The panel polls the authenticated
history every 15 seconds and the current signal every 30 seconds. It shows the
latest saved state per session, signal direction/time and spot levels, verified
contract/lot, entry ask, exit bid, running after-brokerage P&L for a recent bid,
closed gross and after-brokerage P&L, and readable skipped/unresolved reasons.
An expandable audit trail shows recorded transitions. The panel explicitly limits
its display to the latest 500 updates, labels REST quote time as unverified, and
keeps additional taxes/slippage excluded. A closed loss uses a danger badge.

Frontend verification: 48 full-suite tests passed with existing coverage thresholds,
full ESLint and TypeScript checks passed, and the Next.js production build passed.
A focused regression for a closed-loss badge also passed. The `aurum-live-web`
image was rebuilt and deployed. `/nifty` and `/strategies` returned HTTP 200;
unauthenticated `/api/v1/options/sweep-paper/history` returned HTTP 401 as expected.
The worker still needs a market-hours forward signal with timely option quotes to
produce an actual open and closed paper example.
