# syntax=docker/dockerfile:1.7

FROM node:22-alpine AS builder
ENV NEXT_TELEMETRY_DISABLED=1
RUN corepack enable
WORKDIR /app

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json apps/web/package.json
COPY packages/ui/package.json packages/ui/package.json
COPY packages/shared-types/package.json packages/shared-types/package.json
RUN --mount=type=secret,id=custom_ca,required=false \
    if [ -f /run/secrets/custom_ca ]; then \
      export NODE_EXTRA_CA_CERTS=/run/secrets/custom_ca; \
    fi; \
    corepack prepare pnpm@11.16.0 --activate && \
    pnpm install --frozen-lockfile

COPY . .
ENV API_PROXY_TARGET=http://api:8000
RUN pnpm --filter @aurum/web build

FROM node:22-alpine AS runner
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
WORKDIR /app
RUN addgroup --system --gid 10001 aurum && adduser --system --uid 10001 --ingroup aurum aurum
COPY --from=builder --chown=aurum:aurum /app/apps/web/.next/standalone ./
COPY --from=builder --chown=aurum:aurum /app/apps/web/.next/static ./apps/web/.next/static
RUN set -eu; \
    for helper_link in /app/node_modules/.pnpm/next@*/node_modules/@swc/helpers; do \
      test -L "$helper_link"; \
      rm "$helper_link"; \
      ln -s /app/apps/web/node_modules/@swc/helpers "$helper_link"; \
    done
USER aurum
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
