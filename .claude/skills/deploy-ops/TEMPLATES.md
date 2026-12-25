# Deploy templates

Starting shapes for the rules in [SKILL.md](SKILL.md). Service names follow ARCH-6; versions, ports and paths are placeholders, and a spec or plan sets the real ones. Check flags against the installed Docker version before relying on them.

## `/etc/docker/daemon.json` (bootstrap step 5)

```json
{
  "live-restore": true,
  "log-driver": "local",
  "log-opts": { "max-size": "20m", "max-file": "5" }
}
```

Apply with `systemctl restart docker` on a fresh host. Existing containers keep their old log settings until they are re-created.

## `deploy/targets/server.env.example`

```sh
# Deploy settings
DOCKER_CONTEXT=server
SSH_TARGET=vultr-trading-app   # an alias in ~/.ssh/config: host, user trading, key
API_PORT=8000                   # published on 127.0.0.1 only (4.2)
WAIT_TIMEOUT=300

# Secrets (placeholders only in the .example file)
MT5_LOGIN=
MT5_PASSWORD=
MT5_SERVER=
```

`local.env.example` is the same with `DOCKER_CONTEXT=default` and no `SSH_TARGET`.

## `compose.yaml` (backtester, first two services)

```yaml
name: backtester

x-service: &service
  restart: unless-stopped
  init: true
  environment: &env
    TZ: UTC

services:
  mt5:
    <<: *service
    image: backtester-mt5:current       # 1.4: deploy.sh moves `current`
    build:
      context: ./mt5bridge
      tags: [backtester-mt5:${MT5_TAG:-dev}]
    container_name: backtester-mt5        # 3.1: one terminal only
    environment:
      <<: *env
      MT5_LOGIN: ${MT5_LOGIN:?}
      MT5_PASSWORD: ${MT5_PASSWORD:?}
      MT5_SERVER: ${MT5_SERVER:?}
    volumes:
      - mt5-wine:/config                  # Wine prefix and terminal data (3.3)
    stop_grace_period: 60s
    healthcheck:                          # bridge answers and the terminal is connected
      test: ["CMD", "python", "/app/healthcheck.py"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 120s
      start_interval: 5s                  # needs Docker Engine 25+

  app:
    <<: *service
    image: backtester-app:current
    build:
      context: .
      tags: [backtester-app:${APP_TAG:-dev}]
    environment:
      <<: *env
      MT5_BRIDGE_URL: http://mt5:18812
    ports:
      - "127.0.0.1:${API_PORT:-8000}:8000"
    volumes:
      - db:/data/db
      - cache:/data/cache
      - runs:/data/runs
    depends_on:
      mt5: { condition: service_healthy, restart: true }
    stop_grace_period: 30s
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=5).status != 200)"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 30s
      start_interval: 2s

volumes:
  mt5-wine:
  db:
  cache:
  runs:
```

The slim Python image has no `curl`, hence the Python one-liner. `worker` and `live` copy the `app` shape when their stages come.

## `Dockerfile` (Python service with uv)

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:<pinned-version> /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 UV_NO_DEV=1
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-editable
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable

FROM python:3.12-slim
RUN useradd --system --uid 10001 --create-home app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
CMD ["uvicorn", "backtester.entrypoints.api:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "20"]
```

The web UI adds a Node stage before the final one (`react-spa`, "Serving and deploy"). `--host 0.0.0.0` is inside the container; exposure is set by `ports:` (4.1). Named volumes mounted at `/data/*` must be writable by uid 10001: create the folders with `chown` in the final stage.

## `deploy.sh` outline

`backtester/deploy.sh` is the working shape: it reads the target file with `deploy/lib.sh` (`KEY=VALUE` lines, never `source`), prints every `docker` command before it runs it, tags `backtester-app` with the commit SHA and `backtester-mt5` with the tree hash of `mt5bridge/` (1.4), reuses tags already on the target, runs `up --wait`, prunes, and ends with `status.sh`. Copy its structure for `assistant`. Rollback with `--ref <sha>` (6.3) is not built yet.

## Backup job (5.3, 5.4)

```bash
# runs daily from a systemd timer or cron on the server
docker exec backtester-app-1 \
  python -c "import sqlite3; s=sqlite3.connect('/data/db/backtester.db'); d=sqlite3.connect('/data/db/backup/backtester.db'); s.backup(d); d.close()"
v=/var/lib/docker/volumes
# restic records the hostname (a new container ID per container) and `forget` groups by host and
# paths by default, so a new container or a changed path list starts a group that is never pruned.
# A fixed host per project, and `--group-by ''` (one group: the repository is the project's own).
restic backup --host backtester "$v/backtester_db/_data/backup" "$v/backtester_runs/_data" "$v/backtester_cache/_data"
restic forget --group-by '' --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
```

Python's `sqlite3.Connection.backup` does what the `sqlite3` CLI's `.backup` does, and the slim image has no CLI. Restic reads the volumes from the host, so the job runs as root. Where restic sends the data, and how long it keeps it, is decided in the B1.30 spec.
