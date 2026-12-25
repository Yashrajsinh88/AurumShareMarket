# Indian index strategy research — 12 December 2026

## Decision

This phase implements a reproducible, research-only test of two predeclared NIFTY spot rules in [the runner](../scripts/research_india_strategies.py). It does not emit trading signals, option orders, or profitability claims. The next candidate to paper-test is the opening-range breakout (ORB). The simple liquidity sweep/reclaim rule is rejected for NIFTY in its current form. The video CE/PE rules remain unverified until the correct futures, options, and execution data exist.

Run from the repository root with the local private .env.live:

    apps/api/.venv/Scripts/python.exe scripts/research_india_strategies.py

The command reads the Upstox credentials locally, requests historical candles from the authorized API, and prints aggregate JSON. It does not print the token or persist raw data.

## Source audit

The user-provided NIFTY guide contains several dated or unsupported claims:

- NIFTY lot size 25 and Thursday expiry are obsolete. NSE's [lot-size circular](https://nsearchives.nseindia.com/content/circulars/FAOP70616.pdf) changed NIFTY from 75 to 65 for the 2026 contracts, and NSE's [current contract specifications](https://www.nseindia.com/static/products-services/equity-derivatives-contract-specifications) say NIFTY weekly/monthly expiry is Tuesday. Production contract size and expiry must be read from the current contract master, since they can change again.
- BANKNIFTY weekly options in the guide are outdated. The same NSE contract specifications list NIFTY weeklies and BANKNIFTY monthlies.
- A blanket 09:15–15:30 F&O window is outdated after [CAS 2.0](https://www.nseindia.com/static/products-services/closing-auction-session). Expiring index derivatives still close at 15:30; other F&O can continue to 15:45. The research runner deliberately limits every study session to 09:15–15:30 for consistent 75-bar comparisons.
- Fixed IV, Greeks, margins, STT, tax, PCR thresholds, "max pain magnet", and OI-as-support rules are not established by the guide's generic citations. No such number was encoded into the app. Option OI shows positioning, not the location of resting stop orders.

The [video](https://youtu.be/3yQu1sGcH2E) does specify testable ideas: a 3-minute NIFTY futures call setup using Supertrend, RSI >75, traditional pivot R1, Bollinger(20,3.5) upper-band close and Williams %R >-10; and a 3-minute NIFTY spot put setup using Supertrend(10,4), Bollinger(20,3) lower-band close, RSI(14)<25, pivot S1 and ADX(14,14)<30. Both select an option around ₹250 premium. The CE has a 15% premium stop/trail; the PE has a 20% premium stop. The video reports selected curves after 1% slippage, but provides no independently reproducible trade/fill dataset. It says 50+ systems were tried and ~5,000 PE backtests led to one or two survivors; that is a strong multiple-testing risk. Its claims that CE and PE are "totally uncorrelated" and that 3–3.5 standard-deviation Bollinger bands imply normal-distribution coverage do not follow from the rules.

Potential mechanisms: extreme-momentum filters may isolate trend/volatility expansion; premium stops cap planned losses; combining genuinely independent systems may reduce portfolio variance. Failure modes: selection on the test period, few rare outsized winners, gaps and option spreads, IV decay/crush, changing contract/expiry rules, correlated drawdowns, and stop fills worse than a simulated level. The video's seven-strategy portfolio cannot be replicated because five rules and the trade logs are not provided.

## Implemented NIFTY spot study

The runner fetches [Upstox V3 historical 5-minute candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) in vendor-sized windows from 1 June to 11 December 2026. It validates OHLC, requires every one of the 75 regular-session candles, and splits complete sessions by date: first 70% development, last 30% untouched holdout. Both rules were fixed before viewing the result.

1. Liquidity sweep/reclaim: after 09:45, a 5-minute bar moves through the previous complete day's high/low and closes back inside; enter at the next bar open against the sweep, stop beyond the signal extreme, target 1.5R. One trade per day; entry risk must be 0.2–2.0 times the preceding 14-bar ATR.
2. 30-minute ORB: first six bars define the range. After sufficient ATR history, a close breaks the range; enter next bar open in the break direction, stop one ATR from the signal close, target 1.5R. One trade per day.
3. Both stop searching for entries after 14:00 and close any open research trade at the last 09:15–15:30 study bar. On a bar touching stop and target, the stop is counted first. No same-bar entry from a closing signal.

| Rule | Development (93 sessions) | Holdout (41 sessions) | Decision |
| --- | ---: | ---: | --- |
| Liquidity sweep | 36 trades; mean −0.167R gross, −0.305R after 2 spot points | 17 trades; −0.118R, −0.237R | Reject current rule |
| 30-minute ORB | 65 trades; +0.231R gross, +0.112R after 2 spot points | 29 trades; +0.326R, +0.257R | Paper-research candidate only |

There were 134 complete sessions. These are hypothetical spot-index directional returns, not tradable NIFTY spot fills, option P&L, or a forecast. Two index points of round-trip friction are a sensitivity check, not observed option spreads, brokerage, taxes, or impact. The holdout has only 29 ORB trades and one market regime. A positive mean here is insufficient evidence for option buying. Re-running with different parameters on the same holdout would destroy its validity.

## Candidate priority and data gates

1. 30-minute NIFTY ORB: best current underlying-direction candidate; keep in research/paper mode. Next gate: actual option bid/ask/size at entry and exit, contract master/expiry, charges, market-hours rules, and forward paper fills over multiple expiry cycles.
2. Video CE momentum: plausible trend-expansion idea, but exact test requires 3-minute continuous NIFTY futures, historical option premium quotes for the selected ~₹250 contracts, explicit Supertrend convention, and point-in-time strikes. Do not substitute spot candles for futures or underlying R for option P&L.
3. Video PE momentum: lower priority because ~5,000-search selection is especially vulnerable to overfit; test on a genuinely untouched period with identical costs and rules before paper promotion.

"Liquidity Master" is not a unique defined system in the supplied material. The sweep/reclaim version tested here did not transfer well to NIFTY. The existing app's structural liquidity levels are inferred from price, not observed orders. Gold and Bitcoin may have different session, gap, volume, and funding behavior; neither has an authorized full market-data history in this app, so there is no evidence to rank this rule for those markets yet. For Gold, use an exchange-traded gold instrument with real depth/volume if possible; for BTC, specify venue and instrument because spot/perpetual feeds differ.

Upstox [expired-contract history](https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/) is explicitly restricted to Plus. A free path is to record authorized live option-chain/first-level bid-ask snapshots and the current contract master going forward, then paper-test after enough untouched sessions accumulate. Daily NSE files cannot reproduce intraday premium stops or spread costs. No upgrade is required for this research stage.

The live stack was healthy on 12 December, but the market is closed on Saturday. No live-session performance or broker fills were observed.




## Follow-up: liquidity course reviewed (12 December 2026)

The user supplied the transcript of [Master Liquidity Concepts in 93 Minutes](https://www.youtube.com/watch?v=lSRoNosc4zw). This is a trading concepts course, not a TypeScript course. Its definitions are useful for naming and testing observations, but the causal explanations ("smart money hunted stops" or manipulated price) are hypotheses unless actual order/participant data supports them.

- At 37:11–42:19 it distinguishes **sweep** (slower break and reclaim), **grab** (rapid wick through a level and reclaim), and **run** (break and continuation). The separation between sweep and grab is explicitly subjective in the transcript. The existing engine already records structural sweeps, reclaims, failed reclaims, and breakout states; naming a grab from a candle alone would be a price-pattern label, not proof of hidden stop orders.
- At 41:00–48:35 it proposes body size, close distance, wick size, and volume to judge runs. The first three are testable on completed OHLC candles. NIFTY spot-index volume is zero in the current Upstox feed, so volume confirmation cannot be applied there; use a correctly mapped exchange-traded future or option with validated volume.
- At 1:08:53 it describes fair value gaps. A three-candle gap can be measured, but calling it an unfilled order imbalance or future support/resistance is an unvalidated inference. Keep it separate from true market-session gaps.
- At 1:16:27–1:30:56 it discusses volume profile, footprint, VWAP, and a historical order-book heatmap. These need trades with price/size or timestamped depth snapshots. The current provider deliberately marks trades and depth unavailable; TypeScript UI must display this unavailable state, not generate a heatmap from candles.
- A visible order-book wall can be cancelled or replenished. A heatmap shows displayed liquidity only and does not establish intent, hidden orders, or future fills.

The earlier NIFTY test rejected one specific previous-day sweep/reclaim rule; it does not invalidate all liquidity ideas. The strongest next research candidate remains the opening-range breakout. If we test the course's run-versus-reclaim classification, fix definitions and costs first, use an untouched holdout, and keep the backend as the deterministic signal source. Frontend TypeScript should consume typed API data and show provenance/freshness; it should not infer live order flow from chart pixels.

