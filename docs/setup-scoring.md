# Phase 6 setup scanner and scoring contract

## Scope

Phase 6 adds a deterministic setup scanner for XAUUSD and the configured NSE equity universe. It ranks evidence-backed market setups; it does not predict profit, execute orders, or ask an LLM to manufacture a thesis. The result is always called `Setup Quality`, never probability or win rate.

The scanner consumes the normalized outputs already delivered by Phases 1–5:

```text
configured universe
  → time-bounded market structure and regime
  → confirmed liquidity and breakout state
  → observed volume / relative strength / sector / breadth
  → explicit macro, flow, news and event capabilities
  → location and risk evidence
  → counter-thesis
  → transparent component score
  → lifecycle and ranking
```

No browser calculation participates in scoring. External text is not used as an instruction. News contributes only a deterministic risk/availability component; positive sentiment never becomes a buy signal.

## Universe and chronology

- Gold scope contains canonical `XAUUSD` only.
- India scope contains enabled NSE instruments whose registry metadata marks them `breadth_eligible`.
- Phase 6 enables the existing incremental structure engine for those configured equities. Sector indices remain contextual inputs, not setup candidates.
- Every candidate uses a single `as_of` boundary. Candles, structure events, news and contextual state must be observable at or before that boundary.
- A replay scan at candle N cannot consume an event, pivot, news receipt or context from N+1.
- Current and historical setup snapshots preserve engine version and the versions of their upstream evidence.

## Configurable weights

Weights are backend configuration, validated to sum to 100.

India equity:

| Component | Weight |
|---|---:|
| Structure | 20 |
| Volume | 15 |
| Liquidity | 10 |
| Relative strength | 15 |
| Sector | 10 |
| Market breadth | 10 |
| News | 10 |
| Location / risk | 10 |

Gold:

| Component | Weight |
|---|---:|
| Structure | 20 |
| Liquidity | 15 |
| Flow | 15 |
| Macro | 15 |
| Breakout quality | 10 |
| Session context | 10 |
| News / events | 10 |
| Location | 5 |

Each component exposes:

- configured weight;
- raw score from 0–100, or `null` when unavailable;
- weighted contribution;
- availability;
- deterministic evidence statements and rationale codes;
- limitations.

Unavailable components contribute zero. Scores are never silently renormalized around missing evidence because doing so would overstate setup quality. `evidence_completeness` is the sum of weights with usable evidence.

## Component interpretation

### Structure

Uses the confirmed multi-timeframe hierarchy, 15-minute external/internal structure and regime. Alignment with the candidate direction improves the component. Conflicting or insufficient structure reduces it. Unconfirmed pivots cannot participate.

### Liquidity

Uses confirmed active levels and confirmed sweep/reclaim events. An aligned reclaim is stronger evidence than the mere existence of a nearby level. The scanner describes structural liquidity, not known resting orders.

### Volume and flow

India volume uses the latest time-bounded candle volume versus the previous 20 valid observations and checks whether price direction aligns with the thesis. Gold flow is available only from an authorized futures/order-flow capability; the demo provider therefore returns it as unavailable.

### Relative strength, sector and breadth

India components use the Phase 4 normalized states. Bullish candidates prefer strong relative/sector/breadth state; bearish candidates invert the same deterministic scale. Partial coverage is preserved in limitations.

### Macro

Gold macro is scored only when normalized macro components exist. No macro direction is inferred from missing DXY/yield/Fed data.

### Breakout quality

Uses Phase 2 breakout state and quality. It remains a quality score, not a probability. Confirmed acceptance/retest states can satisfy the setup trigger; pending or failed states cannot.

### Session context

Uses the DST-aware Phase 3 session state. It describes whether a validated session is open/closed and whether its range exists; it does not manufacture session flow.

### News and events

Uses Phase 5 articles visible by both publication and receipt time plus the official event capability. No authorized feed means unavailable, not a neutral synthetic score. High-impact event risk caps a candidate at `WAIT`.

### Location and risk

Uses current price relative to the nearest confirmed liquidity above and below. It measures two-sided room and invalidation clarity, not expected return.

## Direction and setup type

Direction is one of `BULLISH`, `BEARISH`, or `NEUTRAL`. It is selected from confirmed higher/intraday structure, the latest confirmed BOS/CHOCH, breakout state and aligned liquidity events. Conflicting evidence produces `NEUTRAL`; it is never resolved by headline sentiment.

Setup types are deterministic labels:

- `BREAKOUT_CONTINUATION`
- `BREAKDOWN_CONTINUATION`
- `LIQUIDITY_RECLAIM`
- `TREND_PULLBACK`
- `RELATIVE_STRENGTH_WATCH`
- `STRUCTURE_WATCH`

The scanner returns one current assessment per configured candidate instrument rather than every raw technical event.

## Lifecycle

Supported states:

- `READY`: quality meets the configured ready threshold, evidence completeness is sufficient, direction is non-neutral, required structure/liquidity inputs exist, the trigger is already confirmed, and no high event-risk cap applies.
- `FORMING`: quality meets the forming threshold with adequate evidence and direction, but confirmation remains outstanding.
- `WAIT`: evidence is conflicting, incomplete, below threshold, or capped by event/data risk.
- `INVALIDATED`: an active thesis flips direction or a confirmed failure breaches its deterministic invalidation.
- `EXPIRED`: the original time horizon elapsed before confirmation.

Defaults are configurable: ready 80, forming 65, minimum completeness 60%, Gold horizon 360 minutes and India horizon 1,440 minutes. An expired/invalidated row remains in snapshot history; a subsequent scan may begin a new assessment.

`ENABLE_ACTION_LABELS=false` is the safe default. When disabled, the API does not emit `BUY_CANDIDATE` or `SELL_CANDIDATE`; direction and lifecycle remain available. Brokerage execution remains outside V1.

## Confirmation, invalidation and counter-thesis

Candidates expose only levels derived from confirmed structure/liquidity:

- confirmation conditions;
- invalidation conditions;
- upside/downside reference levels with source and timeframe;
- risks and unavailable inputs;
- a mandatory counter-thesis explaining what evidence conflicts with or would weaken the view.

No guaranteed-profit language is permitted. The scanner prefers `WAIT` when evidence is weak.

## Persistence and transport

- `setup_candidates` stores the latest assessment per instrument and engine version.
- `setup_snapshots` stores versioned time-bounded history.
- `GET /api/v1/setups` returns ranked/filterable current candidates.
- `GET /api/v1/setups/summary` returns counts and coverage.
- `GET /api/v1/setups/{symbol}` returns the current candidate.
- `GET /api/v1/setups/{symbol}/history` returns snapshot history.
- `setup.scan.update` and `setup.candidate.update` are compact authenticated WebSocket events.
- Celery beat schedules a bounded `setups.scan` task; the API also updates the scanner after canonical Gold/India M5 state updates.

## Ranking

Ranking order is deterministic:

1. lifecycle priority (`READY`, `FORMING`, `WAIT`, then terminal states);
2. Setup Quality descending;
3. evidence completeness descending;
4. symbol ascending.

Ties always resolve identically. Ranking does not imply outcome probability.

## Failure behavior and limitations

- Invalid/stale/unavailable source data cannot become current trusted setup evidence.
- A component failure is isolated and surfaced as unavailable; it does not crash market ingestion.
- If scanner orchestration fails, quote/structure/news pipelines continue and the UI reports setup data temporarily unavailable.
- Demo volume is deterministic fixture volume, clearly labeled `HISTORICAL`/`DEMO DATA`.
- No authorized Gold flow, macro, economic-event, corporate filing or news adapter is bundled. Those component weights remain unearned.
- Options, derivatives OI, brokerage execution, outcome backtesting, AI explanation, and why-market-moved attribution are outside Phase 6.
