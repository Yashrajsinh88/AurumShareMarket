# Phase 3: Gold Intelligence

## Scope

Phase 3 adds an XAUUSD-specific intelligence vertical slice on top of the Phase 1 ingestion and Phase 2 deterministic market-structure foundation. It does not duplicate swing, BOS/CHOCH, liquidity, breakout, or regime calculations. Gold intelligence composes those versioned outputs with session state, macro availability, economic-event risk, and an evidence-grounded analyst response.

The phase adds:

- a `/gold` workstation;
- DST-aware Asia, London, and New York session state;
- a canonical Gold market-state object;
- macro-series and economic-event provider/repository boundaries;
- structural-liquidity and COMEX exchange-liquidity separation;
- high-impact pre-event mode;
- a structured Gold analyst contract and deterministic evidence briefing;
- PostgreSQL persistence, authenticated APIs, compact WebSocket updates, and tests.

## Data and trust boundaries

XAUUSD spot structure remains distinct from COMEX futures flow. Phase 3 does not bundle a licensed COMEX, macro, calendar, news, or LLM provider. Missing capabilities return `UNAVAILABLE` with a reason and provenance metadata; they are never replaced with generated prices, macro observations, calendar events, order flow, or news.

The deterministic evidence briefing is not represented as LLM output. Its response exposes `generation_mode=DETERMINISTIC` and `ai_status=UNAVAILABLE` until a configured analysis provider is added. This preserves a useful bull/bear/range/counter-thesis view without mislabeling templates as artificial intelligence.

Provider payloads are untrusted input. Future adapters must normalize timestamps, source, receipt time, freshness, and quality before repository persistence. Credentials remain backend-only.

## Session engine

Session definitions use IANA time zones and local wall-clock schedules:

| Session | Zone | Local window |
| --- | --- | --- |
| Asia | `Asia/Tokyo` | 09:00–18:00 |
| London | `Europe/London` | 08:00–17:00 |
| New York | `America/New_York` | 08:00–17:00 |

`zoneinfo` converts each local session window to UTC for the relevant venue date. Therefore London and New York UTC boundaries change with daylight-saving transitions; no fixed IST/UTC offsets are embedded in business logic.

For each session, the engine derives open, high, low, close, range, candle count, status (`UPCOMING`, `OPEN`, `CLOSED`, or `UNAVAILABLE`), and related confirmed sweep/breakout events. Values exist only when validated candles occur inside the session window.

## Macro and event architecture

The Gold macro contract covers:

- dollar context;
- US 2Y and 10Y yields;
- real yields;
- Fed expectations;
- risk sentiment;
- silver confirmation/divergence.

Each component has an independent observation time, source, frequency, freshness, and quality. A daily observation can never be presented as a live tick. Empty repositories produce explicit unavailable components.

Economic events store provider identity, schedule, importance, previous/consensus/actual values when supplied, affected assets, status, freshness, and quality. Phase 3 does not seed invented events. Event mode activates only when an actually stored high-impact XAUUSD event is within the configured lead window. It never predicts the release result.

## Canonical Gold state

The Gold market state contains:

- current normalized quote and historical change context;
- Phase 2 multi-timeframe, external/internal structure, and regime;
- nearest structural liquidity above/below and recent sweep;
- breakout state and deterministic quality where an event exists;
- session ranges and status;
- macro components with per-series availability;
- upcoming events and event mode;
- COMEX exchange-liquidity availability, kept separate from structural liquidity;
- aggregate data quality, freshness, engine version, and limitations.

The current canonical state is upserted by instrument and engine version. Session snapshots are upserted by instrument, venue date, session, and engine version. WebSocket messages contain compact current-state changes, not historical collections.

## Gold analyst contract

The analyst response is structured and distinguishes facts, inferences, scenarios, unknowns, and limitations. It includes:

- current state and concise summary;
- evidence quality;
- structure, liquidity, macro, and event-risk sections;
- bull, bear, and range cases;
- confirmation and invalidation conditions;
- mandatory counter-evidence;
- data limitations;
- generation mode and AI availability.

Deterministic facts are supplied by typed tool functions over canonical state. A future LLM adapter may narrate only that compact state and must log tool inputs/outputs without secrets. It may not calculate prices, structure, sessions, macro values, or events.

## API and WebSocket contracts

Authenticated endpoints:

- `GET /api/v1/gold/state`
- `GET /api/v1/gold/sessions`
- `GET /api/v1/gold/macro`
- `GET /api/v1/gold/events`
- `GET /api/v1/gold/analysis`

Incremental events:

- `gold.state.update`
- `gold.session.update`
- `gold.event_mode.update`

## Failure behavior

- Phase 2 structure failure marks Gold structure unavailable without fabricating a replacement.
- Empty macro/event repositories return typed unavailable states.
- A session with no validated candles is unavailable, not a zero-valued range.
- Stale or invalid inputs preserve the last valid deterministic state while degrading freshness/quality.
- Gold calculation failures are logged with instrument, candle time, and engine version; the market stream continues.

## Known limitations

- The bundled demo replay is historical and accelerated; it is never promoted to live.
- No licensed COMEX flow/depth/OI provider is bundled.
- No live macro or official economic-calendar adapter is bundled.
- No LLM provider is configured by default; the analyst panel clearly labels deterministic briefing versus AI availability.
- Session windows are configurable domain definitions, not exchange settlement calendars; holiday/early-close calendars require an authorized calendar adapter.
