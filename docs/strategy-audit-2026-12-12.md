# NIFTY strategy research audit — 12 December 2026

Scope: code review of `nifty-orb`, `nifty-sweep`, and `nifty-swing-breakout` in the spot backtest API. No strategy thresholds were tuned or changed in this audit. Results are NIFTY spot directional simulations, never option P&L or executable index fills.

## Shared execution and data limits

- The API requests Upstox historical bars through yesterday IST, and the provider discards bars whose nominal duration has not elapsed. Intraday signals use a completed bar and the next bar's open. Daily signals use a completed daily bar and the next recorded session's open. The 30-minute final partial session bar is excluded from signal generation.
- Intraday ORB and sweep require the full expected regular-session grid (75/25/13 bars for 5/15/30 minutes). Missing or shortened sessions are excluded. A 30-minute final bar is implicitly treated as a partial 15-minute bar; the source's exact close timestamp is not independently checked.
- Intraday stop gaps now exit at the first observed open beyond the stop, as daily and intraday swing already did. If a bar spans both stop and target, stop wins. Fills at the next exact bar open, stop or target are model assumptions. There is no spread, depth, market impact, order latency or queue position. A fixed user-entered point cost cannot stand in for option premium, brokerage, STT, exchange fees, slippage or IV changes.
- Expiry Tuesday, contract rolls and holiday/shortened schedules are not modeled in a spot-index return. The 2026 NSE F&O holiday list comes from [NSE/FAOP/71777](https://nsearchives.nseindia.com/content/circulars/FAOP71777.pdf). An unknown weekday gap fails closed for the sweep; verified holiday gaps may retain the prior complete session. Calendar coverage for other years and special sessions is incomplete.
- The report shows trade count, mean and median net R, profit factor, max closed-trade drawdown and losing streak. `R` is each trade's planned spot risk, so summed R is not an account equity return. Max drawdown omits intratrade adverse excursion. The API does not tag tuning versus holdout ranges or supply a walk-forward partition; separate date selections can contaminate an out-of-sample claim.

## Rule review

| Rule | Current interpretation | Main weakness |
| --- | --- | --- |
| `nifty-orb` | First 30 minutes' high/low; a later bar closes through it; entry next bar open with ATR-based risk, 1.5R target. `1D` is a different prior-session range breakout. | Breakout can reverse sharply; the 5m, 15m, 30m, and daily variants cannot share one performance claim. Fill and cost assumptions are especially weak near expiry. |
| `nifty-sweep` | Bar crosses the previous complete session high/low and closes back inside; entry next bar open against the break. | Needs precise calendar/data continuity. A wick-only reclaim has no order-flow evidence. Existing holdout was negative; the rule remains research only. |
| `nifty-swing-breakout` | Daily close above the preceding 20-session high with SMA20>SMA50; buy at next session open, 2 ATR planned stop, 3 ATR target, at most 10 sessions. Intraday modes use daily signal with selected bar execution. | No independent holdout is recorded. Overnight gaps, daily/intraday alignment, corporate/macro events and missing daily bars can materially change outcomes. It is not an option strategy. |

## Evidence and decision

The earlier fixed 5-minute study in `phase-12-india-strategy-research.md` reported 134 complete sessions. Its development/holdout split showed sweep 36/17 trades with negative post-cost mean R in both parts, and ORB 65/29 trades with positive post-cost mean R. These historical figures predate the stop-gap and missing-session fixes; they must be rerun before they are cited as current results. The 29-trade ORB holdout is too small and regime-specific to establish an edge. No verified out-of-sample result for the swing strategy exists in this repository. Accordingly, **no live trading edge is established** for any of the three rules.

Next evidence gate: freeze each rule and cost model, collect more chronological data and option bid/ask snapshots, rerun with the corrected engine, hold out untouched periods across expiry cycles and volatility regimes, and inspect expectancy, drawdown, profit factor and losing streak together. Do not tune using the holdout.
