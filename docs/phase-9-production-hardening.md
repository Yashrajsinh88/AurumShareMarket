# Phase 9 — production hardening

Phase 9 hardens the existing modular monolith for a controlled production deployment. It does
not add trading execution, silently substitute demo data in live mode, or move deterministic
market calculations into the language layer.

## Security boundary

- Production startup rejects the repository JWT secret, insecure cookies, wildcard CORS or host
  rules, non-HTTPS AI gateways, and an exposed metrics endpoint without a bearer token.
- API and authentication limits are enforced through Redis when available and a bounded,
  concurrency-safe local window when Redis is degraded.
- Request IDs are normalized before they enter logs, request bodies are bounded at both Nginx and
  FastAPI, and security responses include HSTS in production.
- Refresh tokens remain opaque digests, provider credentials remain backend-only `SecretStr`
  configuration, and no provider key is stored in the database. Persisted external text remains
  untrusted data.
- Security-relevant authentication outcomes are written to the audit log without passwords,
  tokens, provider secrets, or raw email addresses in denied-login records.
- Production settings reject placeholder or low-diversity secrets, inexact CORS origins, malformed
  allowed hosts, insecure cookie settings, and cookie domains outside the host allowlist.
- Environment-specific custom CAs are optional BuildKit/runtime secrets. They are excluded from
  source control and ordinary build contexts and are never baked into default runtime images.

## Monitoring and readiness

The process exposes three distinct operational surfaces:

1. `/health/live` only proves that the API process can answer.
2. `/health/ready` checks the database, Redis policy, and market-stream task. Mandatory dependency
   failure returns `503`; optional Redis degradation remains visible without inventing health.
3. `/metrics` emits bounded-cardinality Prometheus text and requires the configured bearer token
   in production.

The authenticated data-health workspace also reports component state, process uptime, active
WebSocket clients, rate-limit backend, stream reconnect count, and the active provider route.

## Provider resilience

Market-data providers run behind a failover pool with per-provider circuit state. A request is
retried only against another configured provider with the same demo/live classification and the
required capability. Live mode can never fail over to demo replay. Since no licensed live adapter
is bundled, live startup still fails closed until authorized adapters are registered.

The market-stream supervisor reconnects with bounded exponential backoff after transport failure,
records the failure in data-source health, and resumes from persisted candle cursors. AI gateway
URLs may be configured as ordered redundant endpoints; invalid or unavailable gateways still fall
back to the audited deterministic Phase 8 response, not an invented answer.

## WebSocket resilience

The browser uses exponential backoff with jitter, ping/pong liveness checks, duplicate sequence
rejection, and immediate recovery when the browser returns online. The server limits connection
attempts, subscription count, frame size, and idle time. Reconnects receive a new sequence epoch;
the browser resets its sequence guard only after the authenticated connection is accepted.

## Auditability

Audit rows include action, outcome, request ID, actor where known, bounded metadata, source IP,
and creation time. An admin-only, paginated endpoint exposes recent audit records. Phase 8 AI
analysis/tool records remain the detailed evidence audit for model-facing requests.

## Load verification

`scripts/load_test.py` provides a reproducible asynchronous smoke-load gate. It can authenticate
once using credentials supplied only through environment variables, exercise selected read paths,
and fail on error-rate or latency thresholds. It is a single-host validation harness, not a claim
of exchange-scale capacity.

## Production container topology

`docker-compose.production.yml` layers one-shot migrations, non-root application containers,
read-only filesystems, bounded logs/resources, health-gated startup, and a private backend network
over the development Compose topology. TLS must terminate at the documented trusted edge. Secrets
must come from the deployment secret store or a protected environment file and must never be
baked into images.

## Known boundaries

- Redis degradation falls back to process-local rate limiting; multi-replica coordination is
  therefore degraded until Redis recovers.
- The repository contains interfaces and failover orchestration, but no paid market/news provider
  credentials or licensed adapters.
- The Compose production overlay is prepared and statically reviewable on hosts without Docker,
  but only an actual Docker-capable host can verify image builds and container health.
