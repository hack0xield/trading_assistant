# proxy

The one public entry of a host: a Caddy that owns ports 80 and 443, gets a Let's Encrypt
certificate for each host set and redirects HTTP to HTTPS. It is shared by `backtester` and
`assistant` and runs apart from both. Contract: `../docs/specs/assistant/A0-skeleton/spec.md` D-1.

## Specs

| Feature | Spec |
|---|---|
| Shared HTTPS proxy for both apps | [A0-skeleton](../docs/specs/assistant/A0-skeleton/spec.md) |

## What it serves

| Host | Upstream | What passes |
|---|---|---|
| `PUBLIC_HOST` | `http://backtester:8000` | With `PUBLIC_ACCESS` `read-only` or empty, `GET` and `HEAD` on the read paths only; with `open`, every request. |
| `CHAT_HOST` | `http://assistant:8000` | Every request but `/api/health`, which answers 404. `PUBLIC_ACCESS` does not apply. |

A host left empty serves no site. The upstreams are reached by name on the external Docker network
`trading`, which `deploy.sh` creates when it is missing. Certificates are kept in the volume
`proxy_caddy-data`. The proxy is healthy once it has a certificate for each host set.

## Target files

Copy `deploy/targets/<target>.env.example` to `<target>.env` and `chmod 600` it. It is git-ignored,
read as `KEY=VALUE` lines and never run as shell code.

| Variable | Meaning |
|---|---|
| `DOCKER_CONTEXT` | The Docker context to deploy to (`local`: `default`). A missing context of another target is created from `SSH_TARGET`. |
| `SSH_TARGET` | The server's SSH alias. Unused on `local`. |
| `WAIT_TIMEOUT` | Seconds to wait for the proxy to become healthy (default 300). |
| `PUBLIC_HOST` | `backtester`'s public host name, or empty. |
| `CHAT_HOST` | The assistant's chat host name, or empty. At least one of the two hosts must be set. |
| `PUBLIC_ACCESS` | `open`, `read-only` or empty (read-only). |

## Ops scripts

`<target>` is `local` or `server`. Each prints every `docker` command before running it.

| Script | What it does |
|---|---|
| `./deploy.sh <target>` | Builds the image on the target's daemon, starts the proxy, waits until it is healthy, prunes old images and prints the status. A target other than `local` needs a clean git tree. Stops if a container of another project holds port 80 or 443. |
| `./status.sh <target>` | Image tag, state and health, start time, public mode, disk use. Exits 1 unless the proxy is healthy. |
| `./logs.sh <target> [service] [--since 1h]` | The last 200 log lines, then follows. |
| `./stop.sh <target>` | Stops every container of the project. The certificates stay. |

## A host that runs `backtester`'s old proxy

`backtester` used to run its own proxy on ports 80 and 443. On such a host, deploy in this order:

1. `./deploy.sh <target>` in `backtester/`, which removes its old proxy container as an orphan.
2. `./deploy.sh <target>` in `proxy/`. Set `PUBLIC_HOST` in its target file too: `backtester`
   keeps it in its own for its API's MCP host check and its run links. `PUBLIC_ACCESS` moves from
   `backtester`'s target file to `proxy/`'s.

The public `backtester` address is down from the first deploy until the second one is done. In the
other order the proxy's deploy stops and names the port and the old container, which keeps running
and holds 80 and 443. The old `backtester_caddy-data` volume stays and is no longer used: the new
proxy obtains its certificates again.

`assistant` is deployed on its own, in any order: until it runs, `CHAT_HOST` has nothing to answer.

## Commands

- Install: `uv sync`
- Test: `uv run pytest` (the Caddy tests run containers on the local Docker daemon)
- Lint and format: `uv run ruff check --fix . && uv run ruff format .`
- Checks: `./check.sh` (fast) or `./check.sh --full`
