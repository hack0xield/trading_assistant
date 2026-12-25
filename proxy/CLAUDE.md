# proxy: agent map

The host's one public entry: a Caddy that owns ports 80 and 443 and serves `backtester`'s public
address (`PUBLIC_HOST`) and the assistant's chat (`CHAT_HOST`). Root `../CLAUDE.md` applies too.
Its contract: `../docs/specs/assistant/A0-skeleton/spec.md` D-1.

## Stack
Caddy 2 · Docker Compose · bash scripts; uv, ruff and pytest for the tests only (no Python package).

## Commands
- Install: `uv sync`
- Test: `uv run pytest` (the Caddy tests run containers on the local Docker daemon)
- Lint and format: `uv run ruff check --fix . && uv run ruff format .`
- All checks, check-only: `./check.sh` (fast tier, 30 s) or `./check.sh --full` (adds `slow`)
- Deploy and ops: `./deploy.sh <target>` · `./status.sh <target>` · `./logs.sh <target>` · `./stop.sh <target>` (`local` or `server`)

## Conventions
- `deploy/Caddyfile` is baked into the image; no bind mounts of repo files on a target.
- A site is a snippet imported by `PUBLIC_SITE` or `CHAT_SITE`, which `compose.yaml` sets when the host is set.

## Gotchas
- `backtester`'s public rules (`PUBLIC_ACCESS`) are a contract of `B2-run-viewer` and `B6-open-access`: change them only by a spec.
- The upstreams are `backtester:8000` and `assistant:8000` on the external `trading` network.
- `deploy/targets/*.env` holds real settings: never read or edit it; edit the `.env.example` files.

Before starting → `INSIGHTS.md`.
