# FDE OS on a server: the Next app and the Python engine in one image.
#
# They share an image because the app runs the engine as a subprocess
# (platform/src/lib/engine.ts resolves ../engine from its own working
# directory), so the two keep the repository's layout: /app/platform and
# /app/engine. Splitting them into two containers would turn that subprocess
# call into a network service, which is the change the engine README argues
# against for one operator.

FROM node:22-bookworm-slim

# The slim image has no system CA bundle. Node never notices — it ships its
# own — but the engine's Python verifies TLS against the system store, so
# without this every model call fails with CERTIFICATE_VERIFY_FAILED while
# the app itself looks healthy.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# uv installs the engine's Python and its dependencies from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    UV_LINK_MODE=copy \
    NEXT_TELEMETRY_DISABLED=1

WORKDIR /app

# Engine first: its lockfile changes less often than the app's source.
COPY engine/pyproject.toml engine/uv.lock engine/
RUN cd engine && uv sync --frozen --no-dev --no-install-project --python 3.12
COPY engine/ engine/
RUN cd engine && uv sync --frozen --no-dev --python 3.12

# The app. Dev dependencies stay: `npm run db:migrate` runs through tsx at
# container start, and keeping it avoids a second migration path.
COPY platform/package.json platform/package-lock.json platform/
RUN cd platform && npm ci --no-audit --no-fund
COPY platform/ platform/
RUN cd platform && NODE_ENV=production npm run build

# What the running app writes to: its build cache and the database directory.
RUN mkdir -p /data && chown -R node:node /data platform/.next
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/

WORKDIR /app/platform
ENV NODE_ENV=production \
    DATABASE_URL=file:/data/local.db
EXPOSE 3000

# Migrate (idempotent), then serve. The database lives on a volume at /data.
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["sh", "-c", "npm run -s db:migrate && exec npx next start -H 0.0.0.0 -p 3000"]
