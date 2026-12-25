# NSE equity swing rerun, 14 December 2026

This rerun kept the signal, ATR, stop, target, entry, exit and calendar rules unchanged.
Capital was ₹100,000 and fixed planned price risk was ₹1,000 per trade. The periods
were run separately with independent starting cash. Gross R removes costs and
slippage from each executed trade's raw entry and exit; net R uses adverse 5 bps
slippage per fill and explicit delivery charges. Both are calculated on the same
closed trades and their actual sized quantity. Open/invalid trades are excluded.

| Period | Closed trades | Average gross R | Average net R | Total gross R | Total net R | Net cash P&L | Max closed-trade drawdown | Max capital in use |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2015-01-01–2023-11-30 | 87 | -0.029 | -0.477 | -2.543 | -41.525 | -₹16,322.00 | ₹20,150.46 | ₹103,650.12 |
| 2023-12-01–2026-12-11 | 177 | -0.095 | -0.431 | -16.761 | -76.205 | -₹32,218.61 | ₹37,091.14 | ₹101,807.11 |

Both periods have negative gross and net average R. This fixed hypothesis did not
show a positive edge. Profit factors after costs were 0.582 and 0.584 respectively.
Maximum capital in use is the sum of entry fills and entry costs of simultaneously
open positions, including unresolved invalid positions. It can exceed the initial
₹100,000 after earlier realized gains. Cash alone is **not** account equity:
the early run ended with ₹17.13 cash because four invalid positions remained locked;
the recent run ended with ₹40,729.42 cash and three OPEN positions. No unrealized
value was invented for these positions.

## Signal, skip and data coverage

The early run had 660 zero-quantity skips, 101 signals ignored while a trade was
already open, one entry gap/action skip and one final-day signal without a next
session. Four entered trades were invalidated due to missing stock candles on
NIFTY-observed sessions: TCS on 2015-02-28; ICICIBANK, MARUTI and DRREDDY on
2016-10-30. Their entry capital remains locked and their P&L is not counted.
The recent run had 29 zero-quantity skips and 191 open-trade ignored signals;
it had no invalid trades or missing stock sessions in the study period.

- **MARUTI:** 16 early and 11 recent closed trades, below 30 in each period.
  Early: 24 open-trade signals ignored, five zero-quantity skips, one invalid trade.
  Recent: 14 open-trade signals ignored and five zero-quantity skips.
- **TCS:** zero early closed trades because its only entered trade was invalidated
  on the missing 2015-02-28 session; one subsequent signal was ignored while that
  trade was open. Recent: six closed trades, six zero-quantity skips, five
  open-trade signals ignored, and three positions still OPEN at the period end
  across SUNPHARMA, INFY and TCS (one TCS).
- **TATAMOTORS:** explicitly disabled in live configuration, with no TATAMOTORS
  or TMPV instrument key. No candle or trade was substituted. The 14 October 2025
  TMPV demerger remains a known barrier if a verified mapping is later configured.

All per-stock closed-trade counts remain below 30 in each separate period: **too
few to judge** individually. The stock list was selected in December 2026, so the
early run has severe selection/survivorship bias. Its 660 zero-quantity skips and
four permanently invalid positions make the later part of that period especially
hard to interpret as a portfolio simulation.

The early Upstox snapshot contains duplicate candles on 2015-12-31. Eight stocks
had identical duplicates, retained once with an audit entry. ICICIBANK's two
candles conflict; that date was treated as missing. No substitute was chosen.
Missing NIFTY dates cannot be distinguished from exchange closures from this
provider alone.

## Corporate-action checks

Known action dates are continuity barriers. No indicator window, pending entry or
open trade crosses them. A smooth before/after close ratio alone does not prove
that all historical OHLC and volume fields are correctly adjusted.

| Event | Prior close | Event-date close | Observation |
| --- | ---: | ---: | --- |
| RELIANCE / Jio Financial demerger, 20 Jul 2023 | ₹1,354.40 (19 Jul) | ₹1,309.90 (20 Jul) | 0.967 ratio; adjustment unverified, crossing blocked |
| RELIANCE 1:1 bonus, 28 Oct 2024 | ₹1,327.85 (25 Oct) | ₹1,334.35 (28 Oct) | Continuous series, adjustment unverified, crossing blocked |
| DRREDDY 1:5 split, 28 Oct 2024 | ₹1,302.95 (25 Oct) | ₹1,311.50 (28 Oct) | Continuous series, adjustment unverified, crossing blocked |
| HDFCBANK 1:1 bonus, 26 Aug 2025 ex-date | ₹982.00 (25 Aug) | ₹973.40 (26 Aug) | Continuous series, adjustment unverified, crossing blocked |

[Reliance annual report](https://www.ril.com/sites/default/files/2024-08/RIL_ANNUALREPORT_2023-24.pdf)
records the Jio Financial demerger and 20 July 2023 record date. The other action
sources are embedded in the snapshot/report. The provider did not supply an
adjustment certificate. Historical cash sizing may therefore differ from actual
executable share quantities on those dates.

## Current Angel One cost scenario

[Angel One's current price list](https://www.angelone.in/exchange-transaction-charges)
states equity delivery brokerage is the lower of ₹20 or 0.1% per executed order,
minimum ₹5, plus 18% GST. DP is ₹20 + GST per ISIN debit, applied here as ₹23.60
on each sell. Published delivery STT is 0.1% on both sides, NSE transaction charge
0.0030699%, stamp duty 0.015% buy, SEBI ₹10/crore and IPFT 0.0000001%; GST on
eligible service charges is included in the explicit buy/sell turnover aggregates
of 11.87406 and 10.37406 bps. Five bps adverse slippage per side is an assumption,
not a published broker fee. Exact contract-note rounding, historical changes to
charges, account fees and income tax were not reconstructed. These are **current
rates applied uniformly to historical trades**, a scenario rather than actual
historical Angel One statements.

Each period has a checksum-protected raw Upstox dataset and `report.json`,
`trades.csv` and `skips.csv` in its ignored `research-data/` directory. `skips.csv`
includes every identified skipped signal, invalidated entered trade and configured
stock exclusion. The report includes all detected duplicate-candle anomalies.
