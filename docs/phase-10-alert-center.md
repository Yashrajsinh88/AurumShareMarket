# Phase 10 — alert center

Phase 10 adds a unified, source-agnostic alert center on top of the Phase 5/6 signal
engines. The setup scanner and news intelligence already detect meaningful states
(setups reaching READY/INVALIDATED, high-impact news with measured reaction context), but nothing today surfaces them in one place, pushes them live, or lets
an operator acknowledge/dismiss them. This phase closes that gap. It does not add
trading execution, backtesting, or new analysis dimensions.

## What exists (reused, not rebuilt)

- News impact alerts: `AlertRecord` (table `alerts`), `NewsIntelligenceService._build_alerts`,
  `NewsImpactAlert` / `NewsAlertFeed`, and the `/news/alerts` route. Left untouched.
- Setup transitions: `SetupScannerService.scan()` already computes the `changed`
  candidate list; `process_candle` is the realtime path that publishes
  `setup.candidate.update` / `setup.scan.update` frames.
- Push channel: `WebSocketHub.publish(event_type, instrument, payload)` and the
  `MarketEvent` envelope (`{type, instrument, sequence, emitted_at, payload}`).
  Browser client: `useMarketStream(symbols, onEvent)` + `createSequenceGuard`.
- Audit: `add_audit_log(session, ...)` in `services/audit.py`.
- Web shell: a non-functional `Bell` button already sits in `components/app-shell.tsx:83`;
  the `navigation` array (line 14) is where a route is registered.

## Design

A new **additive** `alert_events` table and `AlertCenterService` become the single
unified feed. Both the setup scanner and the news pipeline write into it. The legacy
`alerts` table and `news.alerts()` stay as-is, so nothing that works today changes
behavior; the new store is strictly additive and idempotent.

### Alert identity
- `source_type`: `NEWS` | `SETUP` (StrEnum).
- `reference_id`: UUID pointing at the originating record (article id or setup
  candidate id); nullable for synthetic/system alerts.
- Dedup key: `UniqueConstraint(source_type, reference_id, alert_type, instrument,
  name="uq_alert_event_dedup")` so re-scans / re-ingestion never create duplicates.

### Signals emitted
- `SETUP_READY` — a candidate transitions into `READY`. severity = `HIGH` when
  `setup_quality >= alert_setup_ready_quality (default 80)`, else `MEDIUM`. `instrument = symbol`.
- `SETUP_INVALIDATED` — a candidate transitions into `INVALIDATED`. severity `MEDIUM`.
  Gated by `alerts_setup_invalidation: bool = True`.
- `NEWS_IMPACT` — mirrored from the existing `NewsIntelligenceService._build_alerts`
  output so news alerts appear in the unified feed too.

### Data + service
- `models/alerts.py` — `AlertEventRecord` (table `alert_events`): `id`, `source_type`,
  `reference_id`, `instrument` (nullable), `alert_type`, `severity`, `title`,
  `message`, `triggered_at`, `status` (`ACTIVE`/`ACKNOWLEDGED`/`DISMISSED`),
  `payload` (JSON), + `TimestampMixin`. Register in `models/__init__.py`.
- `schemas/alerts.py` — Pydantic `AlertEvent`, `AlertEventFeed`, `AlertEventSummary`,
  `AlertSourceType`, `AlertStatus` (frozen `BaseModel`, snake_case).
- `services/alerts.py` — `AlertCenterService(session_factory, *, hub=None)`:
  - `async raise_alert(source_type, *, reference_id, alert_type, severity, instrument,
    title, message, payload)` → upserts on the dedup key, returns the record; if
    `hub` is set and the row was newly created, `await hub.publish("alert.event",
    instrument or "SYSTEM", record_dict)`.
  - `async feed(*, source_type=None, status=None, instrument=None, limit=100)` →
    `AlertEventFeed` (most recent first, bounded).
  - `async summary()` → `AlertEventSummary` (counts by source_type / status /
    severity, most-recent `as_of`).
  - `async acknowledge(id)` / `async dismiss(id)` → set status, write an
    `add_audit_log` row (`alerts.acknowledge` / `alerts.dismiss`).

### Hooking generation (surgical, backward-compatible)
- `SetupScannerService.__init__` gains `alert_center: AlertCenterService | None = None`.
  At the end of `scan()`, for each `changed` candidate, detect the transition
  (`previous` vs `current` status) and call `raise_alert(...)` for READY and, when
  enabled, INVALIDATED. When constructed without an alert center (existing tests),
  this is a no-op.
- `NewsIntelligenceService.__init__` gains `alert_center: AlertCenterService | None =
  None`. In `ingest(...)`, after the existing `_build_alerts` commit, mirror each
  created `AlertRecord` into the alert center.
- `main.py` and `workers/celery_app.py`: construct one `AlertCenterService`
  (hub-bound in the API; hub-less in the worker) and pass it into the scanner and
  news services. Expose it as `application.state.alert_center_service`.
  In the Celery `_scan_setups` path (no hub) alerts are persisted but not pushed —
  the web picks them up on its next invalidate; dedup keeps it idempotent.

### API
- `api/v1/alerts.py` — `APIRouter(prefix="/alerts")`:
  - `GET ""` → `AlertEventFeed` (filters: `source_type`, `status`, `instrument`,
    `limit`).
  - `GET "/summary"` → `AlertEventSummary`.
  - `POST "/{alert_id}/acknowledge"` and `POST "/{alert_id}/dismiss"` → updated
    `AlertEvent` (404 when unknown).
  All routes use `Depends(get_current_user)`; the two writes also carry an
  `AuditOutcome` via `add_audit_log`. Register in `api/router.py`.

### Config (`core/config.py`)
- `alerts_enabled: bool = True`
- `alert_retention_days: int = Field(default=30, ge=1, le=365)`
- `alert_page_limit: int = Field(default=100, ge=10, le=500)`
- `alerts_setup_invalidation: bool = True`
No production safety validator change needed (purely additive, no secrets).

### Migration
- `alembic/versions/20260821_0010_phase10_alert_center.py` — `down_revision =
  "20260820_0009"`; `create_table("alert_events", ...)` + indexes
  `(source_type, status, triggered_at)`, `(instrument, triggered_at)`, and the
  dedup unique constraint. `downgrade()` drops the table.

### Web
- `packages/shared-types/src/index.ts` — add `AlertSourceType`, `AlertStatus`,
  `AlertEvent`, `AlertEventFeed`, `AlertEventSummary` (snake_case, mirroring the
  Pydantic models).
- `components/alert-panels.tsx` — `AlertCenterTable`, `AlertRow` (severity→badge
  tone mapper `alertSeverityTone`), `AlertSummaryTiles`. Reuse `Panel` /
  `StatusBadge` / `Metric` from `@aurum/ui`; row markup in plain JSX (matches
  `setup-panels.tsx`).
- `features/alerts/alerts-dashboard.tsx` — `"use client"` dashboard: filter state,
  two `useQuery` calls (`["alerts","feed",…]`, `["alerts","summary"]`), a
  `useMarketStream` subscription that invalidates `["alerts"]` on `alert.event`
  frames, and acknowledge/dismiss handlers that `POST` then invalidate.
- `app/alerts/page.tsx` — the 10-line shell (`AuthGate` + `AppShell` + dashboard).
- `components/app-shell.tsx` — add `{ href: "/alerts", label: "Alerts", icon: Bell }`
  to `navigation`; wire the existing dead `Bell` button (line 83) to link to `/alerts`.

### Tests
- API: `tests/test_alert_center.py` — raise/acknowledge/dismiss/summary against the
  in-memory SQLite `session_factory`; assert dedup idempotency and hub-publish on
  new row. `tests/test_alert_http.py` — router feed/acknowledge/dismiss + audit row.
- Extend `test_setup_pipeline.py` / `test_news_pipeline.py` to assert a
  `SETUP_READY` / `NEWS_IMPACT` alert row appears when the service is wired with an
  alert center.
- Web: `components/alert-center.test.tsx` — render `AlertCenterTable` with typed
  fixtures, assert `alertSeverityTone` mapping, and a click-through on
  acknowledge/dismiss. Add `/alerts` to the `e2e/smoke.spec.ts` nav walk.

## Out of scope (later phases)
- Setup-profile backtesting (the user-selected deferral).
- Push delivery to external channels (email/webhook/Slack) — in-app only.
- Per-user alert subscriptions / thresholds — global operator feed only.

## Acceptance
- `alembic upgrade head` creates `alert_events`; `auto_create_schema` path covers it.
- A setup reaching READY and a high-impact news event both appear in one `/alerts`
  feed and as a live `alert.event` frame; acknowledge/dismiss persist + audit.
- `/alerts` renders in the web shell with a live-updating feed and working Bell link.
- `pnpm build`, `pnpm test`, and the API test suite all pass; coverage baseline
  holds.


## Implemented integrity and delivery contract (December 10, 2026)

The implementation supersedes the draft identity and transaction descriptions above:

- Migration `20261210_0011` adds a non-null SHA-256 identity covering source, reference,
  type, normalized instrument, and optional occurrence. Setup occurrences use their UTC
  transition timestamp, so a later READY transition on the same candidate is retained.
  Database conflict handling makes concurrent retries idempotent, including global alerts.
  Existing IDs and review states are preserved. Legacy duplicates remain as historical rows.
  A downgrade refuses repeated identities instead of silently deleting their history.
- News and setup writers stage alert rows in the same database transaction as their source
  records. Setup transition detection compares the persisted snapshot. Push occurs after commit;
  transport failure leaves the durable feed available for recovery.
- Every action requires authentication and CSRF validation. Audit records include the actor,
  validated request ID, previous/new status, and outcome. Repeated identical actions are no-ops.
  Dismissed alerts cannot be acknowledged again (HTTP 409). Review state is shared by operators.
- Both worker news polling and setup scanning honor `ALERTS_ENABLED`. Existing alerts remain
  readable when generation is disabled. API-local changes push immediately; worker events and
  changes from another API process are recovered by the dashboard's 15-second polling and
  reconnect refresh. Cross-process WebSocket fan-out is not implemented.
- Severity filtering occurs in the database before pagination. `limit` is capped by
  `ALERT_PAGE_LIMIT`; `offset` selects the next page. The UI shows loading, stale-fetch errors,
  failed actions, pending controls, and provenance at trigger time. Missing legacy provenance
  is explicitly UNAVAILABLE. Historical alerts are never labeled live observations.
- A daily Celery job deletes only dismissed alerts whose last review is older than
  `ALERT_RETENTION_DAYS` (default 30). Active and acknowledged work stays available.
  Retained totals therefore are not all-time counts. Deletion also removes that alert's dedup
  identity; deliberately replaying a deleted source occurrence may create it again.

Apply `alembic upgrade head` before running the updated API or workers. Back up an existing
production database first. SQLite migration tests cover legacy IDs, statuses, null identities,
and a lossless downgrade; PostgreSQL deployment validation is still required before release.
