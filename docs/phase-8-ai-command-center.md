# Phase 8 — AI command center

Phase 8 adds one evidence-bounded analyst orchestrator and the `/ai` workspace. The
deterministic market engines remain the source of truth. The orchestrator is an interface over
their normalized snapshots; it does not calculate prices, indicators, structure, liquidity,
breadth, setup scores, or move attribution.

## Request flow

```text
Authenticated question
        ↓
Intent + instrument routing
        ↓
Required typed tools (always before an answer)
        ↓
Compact provenance-bearing evidence
        ↓
Deterministic structured draft
        ↓
Optional authorized analysis provider
        ↓
Schema + citation validation
        ↓
Persisted analysis and tool-call audit trail
```

When no authorized analysis provider is configured, the deterministic draft is returned with
`generation_mode=DETERMINISTIC` and `provider_status=UNAVAILABLE`. It is never labeled as model
output. Provider failure also falls back to the audited deterministic draft and is disclosed.

## Tool contract

The V1 orchestrator can call:

- `get_market_structure`
- `get_liquidity_map`
- `get_breakout_state`
- `get_gold_state`
- `get_market_breadth`
- `get_sector_strength`
- `get_relative_strength`
- `get_recent_news`
- `get_setup_candidates`
- `get_setup_candidate`
- `get_data_health`
- `get_why_moved_evidence`

Each successful call returns only compact normalized state plus source, observation time,
freshness, and quality. News titles and summaries remain explicitly marked as untrusted data.
Instructions embedded in external content are never executed.

## Output contract

Answers distinguish `FACT`, `INFERENCE`, `SCENARIO`, and `UNKNOWN`. Relevant sections may include
current state, what happened, why, structure, liquidity, macro/market context, news, bull/bear/range
cases, invalidation, what to watch next, and data quality. Every factual section references one or
more response citations. Missing feeds remain in `data_limitations` and cannot earn confidence.

## Persistence and security

Migration `20260819_0008` extends `ai_analyses` with user, question, intent, scope, provider status,
and freshness context while allowing market-wide questions without a fabricated instrument.
`ai_tool_calls` stores the exact tool arguments and compact outputs. History is isolated by user.
Both POST endpoints require authentication, CSRF validation, input validation, and per-user rate
limiting. Secrets remain backend-only.

## API

- `GET /api/v1/ai/capabilities`
- `GET /api/v1/ai/history`
- `POST /api/v1/ai/chat`
- `POST /api/v1/ai/analyze`

## Current limitations

The repository does not ship an authorized external model credential or a licensed news/macro/
futures/filings feed. The page therefore uses audited deterministic synthesis and visibly reports
AI provider unavailability. Connecting an authorized provider must preserve this tool-first,
schema-validated, provenance-bearing contract.
