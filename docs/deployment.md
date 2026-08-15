# Deployment

## Development topology

Copy `.env.example` to `.env`, replace authentication/database/Redis secrets, then run:

```bash
docker compose up --build
```

The edge is available at `http://localhost:8080`. Nginx routes browser, API, and WebSocket
traffic over one origin. PostgreSQL and Redis are private Compose services. The development API
entrypoint applies Alembic migrations before serving. Celery worker and beat scheduler remain
separate services so exactly one scheduler emits periodic tasks.

## Production prerequisites

- Terminate TLS at a trusted load balancer in front of Nginx; never expose the internal API,
  PostgreSQL, Redis, worker, scheduler, or metrics port publicly.
- Supply unique high-entropy `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET`, and
  `METRICS_BEARER_TOKEN` values from a deployment secret store or a protected environment file.
- Set exact JSON arrays for `CORS_ORIGINS` (HTTPS only) and `ALLOWED_HOSTS`; wildcards fail
  production startup.
- Decide explicitly between clearly labeled `DATA_MODE=demo` and fail-closed `DATA_MODE=live`.
  Live mode requires registered, licensed provider adapters and never falls back to demo replay.
- Set `COOKIE_DOMAIN` for the public host and keep `COOKIE_SECURE=true`.
- Keep `COOKIE_SAMESITE=lax` unless a reviewed same-site deployment requires the stricter setting.
- Keep registration disabled unless public registration is an intentional business decision.

No provider secret is stored in the database or exposed through a `NEXT_PUBLIC_` variable. If a
future product stores provider credentials, envelope encryption with a managed KMS is required.

Use URL-safe, high-entropy database and Redis passwords because Compose embeds them into private
service URLs. The validator rejects placeholders, missing values, weak diversity, and URL
delimiter characters. It reports field names and policy failures but never prints values.

## Secret-safe configuration validation

Verify that the committed example remains placeholder-only and complete:

```bash
apps/api/.venv/Scripts/python.exe scripts/validate_production_config.py \
  --env-file .env.production.example \
  --template
```

Copy the example to the protected deployment host, replace every placeholder, then validate the
real file before asking Compose to interpolate it:

```bash
apps/api/.venv/Scripts/python.exe scripts/validate_production_config.py \
  --env-file .env.production
```

Missing files, weak values, wildcards, insecure origins/cookies, and invalid live-mode settings
return a non-zero exit without echoing secrets. A safe static audit of the production Compose
model can use the placeholder example without treating it as deployable:

```bash
AURUM_ENV_FILE=.env.production.example docker compose \
  --env-file .env.production.example \
  -f docker-compose.yml \
  -f docker-compose.production.yml \
  config --quiet
```

## Production Compose overlay

Create a protected `.env.production`, then validate the merged model:

```bash
docker compose --env-file .env.production \
  -f docker-compose.yml \
  -f docker-compose.production.yml \
  config
```

Start the stack:

```bash
docker compose --env-file .env.production \
  -f docker-compose.yml \
  -f docker-compose.production.yml \
  up --build -d
```

The overlay adds a one-shot `migrate` service so API replicas never race Alembic, non-root
read-only application containers, dropped capabilities, private service networking, bounded
container logs/resources, Redis-required readiness, and a hardened Nginx configuration. Inspect
`migrate` completion and every health check before routing user traffic.

## Custom CA handling

Ordinary builds use standard public CA bundles and do not include files from `infra/certs`. On a
network that performs authorized TLS inspection, mount its public root only for dependency
installation:

```bash
export AURUM_BUILD_CA_FILE=/absolute/path/to/public-inspection-root.crt
docker compose \
  -f docker-compose.yml \
  -f docker-compose.custom-build-ca.yml \
  build
```

The Dockerfiles consume `custom_ca` as an optional BuildKit secret; it is never copied into a
layer. If an authorized runtime provider also requires custom trust, prepare an
operator-controlled combined bundle containing public roots plus the enterprise root and add:

```bash
export AURUM_RUNTIME_CA_BUNDLE=/absolute/path/to/combined-ca-bundle.pem
docker compose \
  -f docker-compose.yml \
  -f docker-compose.production.yml \
  -f docker-compose.custom-runtime-ca.yml \
  up -d
```

Never use the runtime override with a lone inspection root and never disable TLS verification.

## Health, metrics, and alerts

- `/health/live` proves only that the API process answers.
- `/health/ready` probes PostgreSQL, Redis policy, and market-stream supervision. It returns `503`
  when a mandatory dependency is unavailable.
- `/metrics` requires `Authorization: Bearer <METRICS_BEARER_TOKEN>` in production. The public
  Nginx edge blocks this path; scrape the API over the private network.
- `/api/v1/system/data-health` exposes provider and runtime state to authenticated users.
- `/api/v1/system/audit-logs` is paginated and restricted to `ADMIN`.

Alert on sustained readiness failures, stream reconnect growth, provider failover growth, rate
limit rejection spikes, source-health failures, worker task failures, database saturation, Redis
evictions, and disk/volume pressure. Centralize the JSON logs and preserve request IDs.

## Capacity gate

After startup, run the smoke-load harness from a trusted host:

```bash
python scripts/load_test.py \
  --base-url https://terminal.example.com \
  --requests 1000 \
  --concurrency 50 \
  --max-error-rate 0.01 \
  --max-p95-ms 750
```

To include authenticated data-health reads, inject `AURUM_LOAD_EMAIL` and
`AURUM_LOAD_PASSWORD` into the process environment. Do not put credentials in shell history.
The harness is a repeatable single-host gate, not an exchange-scale capacity claim.

## Database and recovery

- Run automated PostgreSQL backups and encrypted off-host retention.
- Test point-in-time recovery and full restore on a schedule.
- Take a verified backup before schema upgrades and retain the previous application image.
- Apply migrations through the one-shot service before switching traffic.
- Roll back application images first. Run an Alembic downgrade only after reviewing its data-loss
  behavior; not every schema downgrade is lossless.

## Scaling boundary

The current API process owns demo/live stream supervision. Keep one ingestion-owning API instance
until stream ingestion is separated into a leader-elected service; blindly scaling API replicas
would duplicate upstream subscriptions and calculations. Web workers and read-only API capacity
can be separated in a later topology. Run exactly one Celery beat scheduler.

The production overlay is a hardened single-host baseline, not a claim of multi-region high
availability. A Docker-capable deployment host must still verify image builds, health checks,
restart behavior, backup/restore, TLS, and the configured provider adapters.
