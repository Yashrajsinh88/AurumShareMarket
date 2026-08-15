# syntax=docker/dockerfile:1.7

FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /build

COPY apps/api/pyproject.toml ./pyproject.toml
COPY apps/api/app ./app
RUN --mount=type=secret,id=custom_ca,required=false \
    if [ -f /run/secrets/custom_ca ]; then \
      export PIP_CERT=/run/secrets/custom_ca; \
    fi; \
    python -m pip wheel --wheel-dir /wheels .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app/apps/api
COPY --from=builder /wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels aurum-api && rm -rf /wheels

COPY apps/api/alembic.ini ./alembic.ini
COPY apps/api/alembic ./alembic
COPY product.config.json /app/product.config.json
COPY infra/docker/api-entrypoint.sh /usr/local/bin/api-entrypoint
RUN chmod 0755 /usr/local/bin/api-entrypoint \
    && useradd --create-home --uid 10001 aurum \
    && chown -R aurum:aurum /app

USER aurum
EXPOSE 8000
ENTRYPOINT ["api-entrypoint"]
