# Phase 2: deterministic market structure

## Scope and trust boundary

Phase 2 derives auditable market structure from validated candles. It does not create trade signals, forecast prices, or call an LLM. Every output carries `engine_version`, candle provenance, freshness, and an explicit confirmation time. Ambiguous inputs produce neutral or insufficient states.

```text
validated candles
  -> incremental ATR and confirmed pivots
  -> internal/external swing classification
  -> HH/HL/LH/LL and structure state
  -> BOS/CHOCH events
  -> calendar and equal-level references
  -> structural liquidity and sweep/reclaim state
  -> breakout/retest/acceptance state
  -> regime and multi-timeframe hierarchy
  -> persisted normalized market state
  -> REST/WebSocket/UI
```

## Chronology and look-ahead protection

A pivot at candle `N` is only confirmed after the configured number of right-side candles. `pivot_timestamp` records candle `N`; `confirmed_at` records the right-side confirmation candle; `detected_at` records processing time. Downstream algorithms only receive the swing when replay reaches `confirmed_at`.

The engine is event-sourced in candle order. It rejects timestamp reversals and ignores invalid observations. BOS, CHOCH, equal levels, sweeps, and breakouts require reference objects whose `confirmed_at` is no later than the event candle. Deterministic identifiers are derived from instrument, timeframe, event type, source level, and timestamp, so identical inputs and configuration produce identical output.

Batch replay uses the same `process_candle` path as streaming. Tests compare every incremental prefix with a fresh batch calculation over that prefix. A prefix can never contain an event that requires a later candle.

## Configuration profiles

The engine has one implementation and profile-specific parameters:

- `GOLD`: UTC configurable session boundary, wider ATR-normalized equality and sweep thresholds.
- `INDIA_INDEX`: Asia/Kolkata NSE session boundary and index tick/volatility thresholds.
- `INDIA_EQUITY`: Asia/Kolkata NSE session boundary and equity-specific displacement/volume parameters.

Profiles configure pivot bars, ATR period, minimum swing displacement, external significance, equal-level tolerance, BOS/breakout penetration, sweep excursion, reclaim/retest windows, session boundary, and optional volume rules. Strength and quality values are deterministic 0-100 diagnostics, never probabilities.

## ATR and swings

True range is the maximum of high-low, absolute high-previous-close, and absolute low-previous-close. ATR uses Wilder smoothing after a simple seed. Thresholds are expressed as the greater of tick-size floors and ATR multiples.

A swing high/low must be the unique extreme across its left/right window. Ties remain unconfirmed. The pivot must also meet configured displacement. External swings form the primary alternating skeleton when their displacement from the previous external opposite swing exceeds the external ATR threshold. Other valid pivots are internal.

Comparable confirmed highs classify as `HH`, `LH`, or `EQH`; lows classify as `HL`, `LL`, or `EQL`. Equality uses `max(tick_size * ticks, ATR * tolerance)` rather than exact decimal equality.

## Structure, BOS, and CHOCH

External state is `BULLISH`, `BEARISH`, `NEUTRAL`, `TRANSITION`, or `RANGE`. Internal state adds `PULLBACK` and `RECOVERY`. States require consistent confirmed swing classifications; incomplete or conflicting evidence remains neutral.

A wick is never sufficient for BOS. A break requires a close beyond a previously confirmed structural level plus configured ATR penetration and body acceptance. A break aligned with established structure is BOS. The first opposing structural break is CHOCH. Internal CHOCH does not flip external structure; multi-timeframe interpretation preserves that distinction.

## Calendar levels and inferred liquidity

Previous-day open/high/low/close and previous-week high/low use each profile's timezone and session boundary. The engine stores exact interval boundaries. Equal highs/lows require at least two separately confirmed touches and create ATR/tick-sized zones only at the second touch.

All displayed liquidity is labelled **STRUCTURAL LIQUIDITY**. Sources include previous day/week levels, equal-level clusters, external swings, and configured session extremes. They are inferred reference zones, not evidence of resting orders.

A sweep requires that the level existed first and that price exceeds the zone by the configured excursion. A close back through the zone produces `RECLAIMED`; otherwise state becomes `RECLAIM_PENDING`, later `RECLAIMED` or `FAILED_RECLAIM` within a bounded window.

## Breakouts, acceptance, and retests

Meaningful structural levels can produce pending or confirmed breakout/breakdown events. Confirmation uses close location, ATR penetration, body displacement, available relative volume, and follow-through. Missing volume is declared in `missing_components` and contributes no points.

Subsequent behavior can become `RETEST_PENDING`, `RETEST_HOLD`, `RETEST_FAIL`, `FAILED_BREAKOUT`, or `FAILED_BREAKDOWN`. Acceptance/rejection states are based on closes and penetration, never a single tick.

## Regime

Regime combines confirmed external structure, ATR percentile, directional efficiency, normalized range width, and recent break behavior. It can return `TRENDING_UP`, `TRENDING_DOWN`, `RANGING`, `COMPRESSION`, `EXPANSION`, `HIGH_VOLATILITY`, `LOW_VOLATILITY`, or `TRANSITION`. Insufficient samples return `TRANSITION` without invented precision.

## Multi-timeframe hierarchy

Supported timeframes are `5m`, `15m`, `1h`, `4h`, `1D`, and `1W`. Each timeframe runs the same engine. Hierarchy is explicit: weekly/daily/4-hour define higher-timeframe structure, 1-hour/15-minute define intraday condition, and 5-minute defines lower-timeframe behavior. States are never averaged into percentages.

The normalized snapshot exposes per-timeframe states, external/internal structure, regime, last BOS/CHOCH, nearest structural liquidity, breakout state, recent events, data quality, and freshness. Template logic creates the user-facing summary.

## Persistence and incremental processing

Phase 2 adds versioned tables for swing points, structure states/events, liquidity levels/events, breakout events, regimes, and market-state snapshots. Natural event identifiers and database uniqueness constraints make replay idempotent. Indexes cover instrument, timeframe, confirmation/event time, type, and active status.

Historical initialization replays each stored series once. Streaming keeps an in-memory `IncrementalMarketState` per instrument/timeframe and processes only the new candle. Persistence stores new/changed artifacts in one transaction. A structure failure is logged with instrument, timeframe, candle timestamp, and engine version; quote/candle transport continues and structure state becomes unavailable.

## API and transport

Authenticated REST routes expose current structure, multi-timeframe state, event history, structural liquidity, breakouts, and regime. Existing WebSocket connections receive compact incremental events: `structure.update`, `structure.event`, `liquidity.update`, `liquidity.event`, `breakout.update`, `breakout.event`, `regime.update`, and `market_state.update`.

## Known limitations

- Phase 2 describes inferred price structure only; it does not know actual resting liquidity.
- Demo volume is synthetic historical fixture volume and is labelled demo data.
- Exchange holidays are represented by configurable session boundaries; a licensed production calendar must replace the weekday fallback before live deployment.
- Higher-timeframe states remain insufficient until enough chronologically available candles exist.
- No trade recommendation, probability, news, macro, or AI narrative is produced in this phase.
