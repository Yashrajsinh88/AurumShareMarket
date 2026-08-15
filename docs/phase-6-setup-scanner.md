# Phase 6 setup scanner architecture

Phase 6 implements the contract in [setup-scoring.md](setup-scoring.md) as a versioned deterministic engine (`6.0.0`). The service composes existing Phase 2–5 state without moving calculations to the browser or an LLM.

## Runtime composition

```text
StructureService ─┐
GoldService ──────┼─→ SetupScannerService → setup_candidates/setup_snapshots
IndiaService ─────┤                         → REST
NewsService ──────┘                         → WebSocket
                                                ↑
                                   API M5 updates + Celery schedule
```

API initialization order is market history → structure → Gold/India → news capability → setup scan. A scan failure is isolated from market ingestion. Worker scans reconstruct the same services from persisted time-bounded state through the normal initialization path and do not fabricate provider state.

## Security and trust boundaries

Setup endpoints require authentication. Scores contain normalized evidence only; backend-only article text and credentials are not serialized. Configuration is validated at process startup. Candidate text is produced from fixed templates, so untrusted news content cannot inject instructions.

## Data-quality boundary

Candidate freshness and quality are the worst trusted state among required inputs. `INVALID`, `STALE`, and `UNAVAILABLE` inputs do not receive points. Historical replay remains labeled historical at the candidate and page level.

## Known initial constraints

The configured India universe is 12 demo equities, not the full NSE. Gold flow/macro/news inputs remain unavailable until authorized adapters are installed. These limitations intentionally lower completeness and prevent misleading `READY` states.
