# syntax=docker/dockerfile:1
# The app image: the Linux-side backtester and `bt` (B0-mt5-bridge D-6), with the built web UI
# (B1-minimal-chart AC-34). Node runs only in the `web` stage; the runtime image has none (7.5).
FROM node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS web
WORKDIR /web
COPY web/package.json web/package-lock.json /web/
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY web /web
RUN npm run build

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder
COPY --from=ghcr.io/astral-sh/uv:0.9.7@sha256:ba4857bf2a068e9bc0e64eed8563b065908a4cd6bfb66b531a9c424c8e25e142 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 UV_NO_DEV=1
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-editable
COPY pyproject.toml uv.lock /app/
COPY src /app/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN useradd --system --uid 10001 --create-home app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app brokers /app/brokers
COPY --chown=app:app strategies /app/strategies
COPY --chown=app:app datasets /app/datasets
COPY --from=web --chown=app:app /web/dist /app/web/dist
# Mount points of the price-cache, db, runs, datasets and saved-strategies volumes: a new volume takes their owner
# (B1-walking-skeleton AC-48).
RUN install -d -o app -g app /app/data /app/data/price-cache /app/data/db /app/runs \
    /app/data/datasets /app/data/saved-strategies
# `restic` for the backup service (B1-run-store D-10), pinned by tag and digest.
COPY --from=restic/restic:0.18.1@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76 /usr/bin/restic /usr/local/bin/restic
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
CMD ["bt", "--help"]
# The app image tag, reported by GET /api/v1/health (B0-deploy-skeleton AC-20).
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
