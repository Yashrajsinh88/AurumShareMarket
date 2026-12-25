# NSE stock swing research (backend only)

This is a deterministic hypothesis test, not an execution service or evidence of an edge.
The engine is `app/services/equity_swing.py`; the snapshot/replay CLI is
`app/services/equity_swing_runner.py`. No database migration or dependency was added.

## One command: replay the saved real-data run

From the repository root in PowerShell:

```powershell
apps\api\.venv\Scripts\python.exe scripts\backtest_nse_swing.py --dataset research-data/nse-swing-20261213.json --config scripts/nse_swing_config.json --output research-data/swing-review
```

Use a new output directory for each run. Existing reports and input files are not overwritten.
Outputs are `report.json` and `trades.csv`, including OPEN and INVALID records.
The verified run from this implementation is saved in
`research-data/swing-report-verified-20261213/`.
The ignored `research-data/` directory contains the actual local snapshot, not source fixtures.
A replay reads no settings, requires no token or database, and makes no network calls.
Snapshot SHA-256, engine SHA-256 and complete cost configuration are in each report.
The checksum detects accidental changes; it is not proof of vendor authenticity.

To fetch a new dataset, add `--fetch --start YYYY-MM-DD --end YYYY-MM-DD --env-file .env.live`
and choose a new `--dataset` path. The configured database and Upstox service must be reachable
from that process. In Docker deployments the database hostname is usually reachable only
inside the Compose network. `--fetch-only` saves data and prints the corporate-action audit
without requiring a cost configuration. It does not run a performance test.
The environment is consumed privately; exception output does not expose settings or tokens.

## Exact rules and assumptions

- Only validated Upstox LIVE daily candles dated before the snapshot's IST date are accepted.
  Historical is a freshness label; it does not mean demo data. Duplicate input dates fail.
- Previous 20 highs exclude the signal candle. SMA20 and SMA50 include its completed close.
  ATR14 is the arithmetic average of 14 true ranges, including the signal session.
  The existing research library's ATR convention is retained and stated explicitly.
- Enter the next observed NIFTY session at the stock's raw open. Stop is raw open minus
  2 ATR and target is raw open plus 3 ATR. Slippage changes fills, not those levels.
- Gap below stop fills at open; gap above target at target; both touched means stop first.
  The entry session counts as session 1 for the tenth-session close exit.
- One long trade per stock. Ignore signals while open; evaluate the exit session's close.
  A signal on the last available date is reported as not executable within the period.
- Quantity is the lesser of floor(risk / 2 ATR) and the shares affordable including entry
  fees and adverse slippage. Zero quantity is reported. There is no fixed-quantity input.
- Portfolio cash is shared. Simultaneous entries allocate cash alphabetically by stock;
  same-session exits do not finance entries that morning. This is an explicit conservative
  portfolio convention. Risk is fixed at ₹100, 1% of the starting ₹10,000, not compounded.
  It excludes costs and gap overruns; actual losses can exceed ₹100.
- NIFTY candle dates define sessions, including any shortened sessions it contains.
  Missing stock candles inside the 50-session window block a signal. A missing candle
  during an open trade invalidates it. No candle or exit is filled in.
  Invalid positions retain locked capital and exposure; further trades in that stock stop.
- At least three calendar years and 50 NIFTY warmup sessions are required. A stock without
  the requested starting history is ineligible. Missing stock dates are listed explicitly.
  An absent NIFTY date cannot itself distinguish a holiday from a provider omission.
- Known corporate actions are continuity barriers. No signal window or trade can cross
  them. Consecutive-session opening gaps of at least 25% are reported as suspect, but an
  unconfirmed gap still executes the stated gap-stop rule. No adjustment proof is
  currently supplied by the adapter, so even a smooth event ratio does not unlock crossings.
  The gap threshold is a diagnostic, not an exhaustive corporate-action database.

## Costs used in the supplied configuration

User inputs: ₹10,000 initial capital, 1% risk, ₹20 buy and ₹20 sell brokerage; broker Angel One.
The explicit research configuration retains the user's conservative flat ₹20 per side,
adds 18% brokerage GST (₹23.60 each), and includes ₹23.60 DP on sells.
Slippage is an assumption of 5 basis points per side (0.05%), not a broker fee or measured fill.

[Angel One's published schedule](https://www.angelone.in/exchange-transaction-charges)
was checked on 13 December 2026. Delivery brokerage is actually the lower of ₹20 or 0.1%
with a ₹5 minimum; the supplied flat-cost scenario is not an exact contract-note replica.
The published NSE transaction charge is 0.0030699%, IPFT 0.0000001%, SEBI 0.0001%,
STT 0.1% each side, buy stamp duty 0.015%, and GST 18% on eligible service charges.
The all-in turnover aggregates are therefore 11.87406 bps buy and 10.37406 bps sell.
Brokerage GST is in the flat charge and not counted again in those aggregates.

These current rates are a constant research scenario across the whole historical period;
historical fee schedules, exact contract-note rounding, account maintenance and income tax
are not reconstructed. All trades use delivery charges, including same-session exits,
which can overstate actual charges for an intraday round trip. Change the explicit config
for sensitivity tests (for example 10 bps slippage); never tune the strategy on that result.
No cost field silently defaults to zero. Flat round-trip brokerage/GST/DP alone is ₹70.80,
substantial compared with the ₹100 planned price risk.

## Real-data audit on 13 December 2026

Fetched 11 enabled configured NSE stocks plus NIFTY for 11 December 2023 through
11 December 2026, with an extra 160 calendar days of warmup. No missing stock session
was found within that research period. The stock universe was selected today:
selection/survivorship bias applies.

| Stock/action | Before date | Upstox close | After date | Upstox close |
| --- | --- | ---: | --- | ---: |
| RELIANCE 1:1 bonus | 2024-10-25 | 1327.85 | 2024-10-28 | 1334.35 |
| DRREDDY 1:5 split | 2024-10-25 | 1302.95 | 2024-10-28 | 1311.50 |
| HDFCBANK 1:1 bonus | 2025-08-25 | 982.00 | 2025-08-26 | 973.40 |

These ratios are consistent with continuous historical prices, not a raw halving or
one-fifth step. They do not certify correct adjustment of every candle, OHLC field or
volume. Historical prices may be back-adjusted units rather than the actual prices that
could have been traded on those dates. Cash sizing/rounding therefore remains provisional.
Source event references are stored in the snapshot and report.

The live configuration has TATAMOTORS disabled and has **no TATAMOTORS or TMPV key**.
It was excluded rather than silently remapped. NSE currently identifies TMPV with
ISIN INE155A01022; its demerger is dated 14 October 2025.
See [NSE TMPV](https://www.nseindia.com/get-quotes/equity?symbol=TMPV).
The engine has that demerger boundary even though this run has no Tata price series.
Enabling a verified mapping remains a separate configuration decision.

## Reading results

Only CLOSED, valid trades contribute to metrics. Latest 12 months use entry dates strictly
after the end date's prior-year anniversary. OPEN and INVALID trades are exported separately.
The recent cohort is **not automatically an untouched out-of-sample result**. There was no
parameter search in this engine; further tuning would require a separate holdout.

R is net cash P&L divided by entry quantity times 2 ATR; it includes costs and slippage.
Profit factor uses positive net cash P&L divided by absolute negative net cash P&L; a separate
`profit_factor_r` is also exported. No losses means null rather than fabricated infinity.
Drawdown uses closed trades only, grouping same-day exits; it is not mark-to-market drawdown.
Losing streak order for same-day exits is symbol order. Combined R sums trade R, not account
percentage returns. Exposure reports include unresolved invalid positions.
NIFTY comparison is gross price-index buy-and-hold over the same dates, without dividends
or costs, and is not an executable equity-delivery or option P&L benchmark.

The initial costed replay had 111 closed trades, 11.71% net win rate, total -198.41 R,
net P&L approximately **-₹9,095.76**, and final cash ₹904.24. Latest 12 months had
15 closed trades and approximately -₹1,241.20. NIFTY's gross price return was +23.64%.
There were no remaining OPEN or INVALID trades in this replay: the strategy's cash return
on starting capital was -90.96%, compared with the gross NIFTY +23.64% price return.
Maximum simultaneous positions were 6 with ₹409.34 maximum planned open risk.
Cash profit factor was 0.040; closed-trade cash drawdown ₹9,156.94, R drawdown 199.05 R,
and the longest loss run was 27 trades. Average net result was -1.79 R per closed trade.
Every individual stock had fewer than 30 closed trades: **too few to judge**.
Under these assumptions there is no evidence of a usable profitable edge. Costs, small
account sizing, universe selection and unverified adjustment status limit interpretation.

## Verification

Regression tests use clearly synthetic fixtures only for mechanics, not performance claims.
They cover next-open execution, ATR/sizing, ten-session expiry, gaps, ambiguous bars,
missing lookback/entry/trade data, action barriers, cash allocation, exposure, exit-day
signals, future-data independence, open-trade exclusion, mandatory fees, snapshot tampering,
provider failure without substitution, CLI replay and secret-safe failure output.
Run backend pytest with the existing coverage threshold, Ruff check/format and mypy.
The final focused run passed 19 tests with over 90% branch-inclusive coverage across the two
new service modules. Ruff check, Ruff format check and mypy (190 files) passed.
The full backend run completed with 172 passed and 1 existing failure, with 79.87%
overall coverage (the unchanged 78% threshold passed). The failure is
`test_structure_pipeline.py::test_candles_engine_database_api_and_transport_pipeline`:
the existing multi-timeframe structure omits M30 while the test expects every Timeframe.
The full run started before the final six additional swing cases were added; all 19
final swing cases were subsequently verified separately against the final implementation.
On 14 December, the unrelated M30 omission in the multi-timeframe response was fixed.
The affected structure integration and engine tests then passed: 39/39. The 17-minute
full suite was not repeated after that small fix; its other 172 tests had already passed.
