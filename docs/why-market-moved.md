# Why-market-moved attribution contract

The Phase 7 engine ranks evidence that is temporally and directionally consistent with a measured move. It never converts correlation into proof of causality and never promotes unavailable provider data into a conclusion.

## Supported scope and windows

- Instruments: XAUUSD, NIFTY, BANKNIFTY, and the configured 12-stock NSE equity universe.
- Windows: `15m`, `1h`, `TODAY`, and `WEEK`.
- `TODAY` and `WEEK` boundaries use the instrument's registry timezone; all persistence and comparisons remain UTC.
- The price calculation uses validated 5-minute candles at or before the analysis timestamp. Partial historical coverage is disclosed.

## Evidence pipeline

1. Measure open-to-close price change, range, direction, and volume relative to the immediately preceding equal-length baseline.
2. Select structure, liquidity, and breakout events by `confirmed_at`, not their earlier pivot/occurrence timestamp.
3. Query news with both publication and receipt chronology bounded by the analysis timestamp.
4. Add Gold macro/futures capabilities or India breadth/sector/relative-strength/corporate/flow context as applicable.
5. Rank available evidence by deterministic score and stable tie-breaking.
6. Separate primary drivers, supporting factors, technical amplifiers, flow/participation, and conflicting evidence.

Technical structure is never eligible to become a primary fundamental driver. A primary driver requires a driver-class evidence item above the configured threshold. When none exists, the API and UI say so explicitly.

## Confidence and completeness

Capabilities carry explicit weights totaling 100 for each market profile. `AVAILABLE` earns its weight, `PARTIAL` earns half, and `UNAVAILABLE` earns zero. Evidence completeness is not silently renormalized.

Attribution confidence combines the strongest ranked evidence (60%) and evidence completeness (40%). Without a qualifying primary driver, confidence is capped below 50. `HIGH`, `MEDIUM`, `LOW`, and `INSUFFICIENT` are evidence-quality labels, not probabilities that the explanation is true.

Configurable controls:

- `WHY_MOVED_PRIMARY_THRESHOLD`
- `WHY_MOVED_HIGH_CONFIDENCE_THRESHOLD`
- `WHY_MOVED_MEDIUM_CONFIDENCE_THRESHOLD`
- `WHY_MOVED_VOLUME_EXPANSION_RATIO`
- `WHY_MOVED_MAXIMUM_TIMELINE_EVENTS`

## Trust boundaries

- Volume confirms participation only; it does not identify buyers or sellers without licensed directional flow.
- News reaction is temporal association, not causation.
- Breadth and relative strength describe market participation and comparative performance, not a fundamental cause.
- Unavailable macro, COMEX, FII/DII, corporate, or news inputs remain visible in the capability matrix and lower completeness.
- Every response includes the disclaimer: evidence ranking does not prove a single cause.
