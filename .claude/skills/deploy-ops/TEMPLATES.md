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
SSH_TARGET=deploy@203.0.113.10
APP_BIND=127.0.0.1          # 4.2: Tailscale address once the spec picks it
APP_PORT=8000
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
    image: backtester-mt5:${IMAGE_TAG:?}
    build: ./mt5bridge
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
    image: backtester-app:${IMAGE_TAG:?}
    build: .
    environment:
      <<: *env
      MT5_BRIDGE_URL: http://mt5:18812
    ports:
      - "${APP_BIND:?}:${APP_PORT:?}:8000"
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

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

target="${1:?usage: ./deploy.sh <target> [--ref <sha>]}"; shift
ref=""
[[ "${1:-}" == "--ref" ]] && ref="${2:?}"
env_file="deploy/targets/${target}.env"
[[ -f "$env_file" ]] || { echo "missing $env_file (copy ${env_file}.example)"; exit 1; }
set -a; source "$env_file"; set +a

run() { echo "+ $*" >&2; "$@"; }   # stderr, so $(dc ...) captures only output
dc() { run docker --context "$DOCKER_CONTEXT" compose --env-file "$env_file" "$@"; }

if [[ "$DOCKER_CONTEXT" != default ]] && ! docker context inspect "$DOCKER_CONTEXT" >/dev/null 2>&1; then
  run docker context create "$DOCKER_CONTEXT" --docker "host=ssh://${SSH_TARGET}"
fi
run docker --context "$DOCKER_CONTEXT" info --format '{{.ServerVersion}}' >/dev/null

[[ -n "$ref" ]] && run git checkout --detach "$ref"   # restore the branch after, in a trap
[[ -z "$(git status --porcelain)" ]] || { echo "working tree not clean"; exit 1; }
export IMAGE_TAG="$(git rev-parse --short HEAD)"
previous="$(dc images --format json app 2>/dev/null | jq -r '.[0].Tag // empty' || true)"

dc build
if ! dc up -d --remove-orphans --wait --wait-timeout "$WAIT_TIMEOUT"; then
  dc ps
  for s in $(dc ps --format '{{.Service}} {{.Health}}' | awk '$2!="healthy"{print $1}'); do dc logs --tail 100 "$s"; done
  echo "deploy failed; roll back with: ./deploy.sh $target --ref ${previous:-<sha>}"
  exit 1
fi

# keep the last 3 tags of each project image
for img in backtester-app backtester-mt5; do
  docker --context "$DOCKER_CONTEXT" image ls "$img" --format '{{.CreatedAt}}\t{{.Repository}}:{{.Tag}}' \
    | sort -r | tail -n +4 | cut -f2 | xargs -r docker --context "$DOCKER_CONTEXT" image rm
done
./status.sh "$target"
```

An outline, not a finished script: the plan adds the `--ref` trap, `jq` as a dependency or a parse without it, and a test run against `local`.

## Backup job (5.3, 5.4)

```bash
# runs daily from a systemd timer or cron on the server
docker exec backtester-app-1 \
  python -c "import sqlite3; s=sqlite3.connect('/data/db/backtester.db'); d=sqlite3.connect('/data/db/backup/backtester.db'); s.backup(d); d.close()"
v=/var/lib/docker/volumes
restic backup "$v/backtester_db/_data/backup" "$v/backtester_runs/_data" "$v/backtester_cache/_data"
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
```

Python's `sqlite3.Connection.backup` does what the `sqlite3` CLI's `.backup` does, and the slim image has no CLI. Restic reads the volumes from the host, so the job runs as root. Where restic sends the data, and how long it keeps it, is decided in the B1.30 spec.
