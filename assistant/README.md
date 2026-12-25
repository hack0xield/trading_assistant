# assistant

The AI assistant for prop-firm traders: a FastAPI service with a web chat app (`web/`) and the `asst` admin command line. This is its skeleton: it serves the chat page, the health and version endpoints, and keeps a SQLite store. Login and chat come later.

It runs apart from `backtester` and reaches it only over the network. Design: `../docs/specs/assistant/main-spec.md`; skeleton spec: `../docs/specs/assistant/A0-skeleton/spec.md`.

## Specs

| Feature | Spec |
|---|---|
| Skeleton: package, deploy, store, backup | [A0-skeleton](../docs/specs/assistant/A0-skeleton/spec.md) |

## API

- `GET /` — the chat app, built from `web/`.
- `GET /api/health` — `{"status", "version", "db", "backtester"}`; 503 when the store cannot be written. An unreachable `backtester` is reported and stays 200.
- `GET /api/version` — `{"version"}`, read by the chat page.

On the `trading` Docker network the service answers at `http://assistant:8000`. On the host it listens only on `127.0.0.1:${ASSISTANT_PORT}`; the public address is served by the `proxy` project. To reach the server's port: `ssh -L 8100:127.0.0.1:8100 <SSH_TARGET>`.

## Commands

- Install: `uv sync` · `npm ci` in `web/`
- Test: `uv run pytest` · on a real Docker daemon: `uv run pytest -m docker` (deploys a separate `assistant-test` stack and removes it)
- Lint and format: `uv run ruff check --fix . && uv run ruff format . && uv run lint-imports`
- Checks: `./check.sh` (fast) or `./check.sh --full`
- Chat app, in `web/`: `npm run dev` · `npm run check` · `npm run build`
- Admin: `asst version` prints the deployed version

## Ops scripts

`<target>` is `local` or `server`. Each prints every `docker` command before running it.

| Script | What it does |
|---|---|
| `./deploy.sh <target>` | Builds the image on the target's daemon, starts the services, waits until they are healthy, prunes old images and prints the status. A target other than `local` needs a clean git tree. |
| `./status.sh <target>` | Image tag, service state and health, `/api/health`, start times, disk use, last backup. Exits 1 unless every service is healthy. |
| `./logs.sh <target> [service] [--since 1h]` | The last 200 log lines, then follows. |
| `./stop.sh <target>` | Stops every container of the project. Data stays. |
| `./asst.sh <target> <arguments>` | Runs `asst <arguments>` in the running `assistant` service. |
| `./backup.sh <target>` | Takes one backup now. |
| `./restore.sh <target> <snapshot\|latest> <dir>` | Restores a snapshot into an empty folder on the target's host, outside the Docker volumes, and checks the database. |

## Target files

Copy `deploy/targets/<target>.env.example` to `<target>.env` and `chmod 600` it. It is git-ignored, read as `KEY=VALUE` lines and never run as shell code.

| Variable | Meaning |
|---|---|
| `DOCKER_CONTEXT` | Docker context of the target; `default` for `local`. Created on the first deploy to another target. |
| `SSH_TARGET` | `~/.ssh/config` alias of the host; unused on `local`. |
| `WAIT_TIMEOUT` | Seconds `deploy.sh` waits for healthy services (default 300). |
| `ASSISTANT_PORT` | Port on `127.0.0.1` (default 8100). |
| `CHAT_BASE_URL` | The chat's public address; nothing reads it until the login exists. |
| `BACKUP_DIR` | Folder on the target host for the backup repository, outside the Docker volumes; empty turns backups off. Give each project its own folder and password: each job's retention prunes every snapshot in its repository. |
| `RESTIC_PASSWORD` | The repository's password; required with `BACKUP_DIR`. Keep a copy off the server: without it the backups cannot be read. |

The service itself also reads `ASSISTANT_DB`, `APP_VERSION`, `BACKTESTER_URL` and `ASSISTANT_WEB_DIST`; the image and compose file leave their defaults or set them.

## Backups

With `BACKUP_DIR` set, the `backup` service takes one snapshot of the database a day at 03:30 Kyiv time and keeps 7 daily, 4 weekly and 6 monthly ones.

A restore into `<dir>` puts the database at `<dir>/tmp/backup/db/assistant.sqlite3`. To use it, stop the stack, replace the database in the `assistant_db` volume with that file and delete any `-wal` and `-shm` files next to it.
