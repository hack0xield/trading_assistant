# backtester

The backtesting project of Trading Assistant v2: MT5 access through one terminal under Wine, strategy runs on cached bars into stored, reproducible runs, reference data, a run store with backups, a web run viewer, and a REST API with MCP. Planned features: `docs/roadmap-backtester.md`.

This file is for running and operating the project: layout, env vars, commands, deploy and ops. What each feature does, its outputs and its error texts are in its spec; this file links to it and does not restate it (`docs/README.md` 3.5).

## Specs

| Feature | Spec |
|---|---|
| Layers and import contract | [B0-onion-layout](../docs/specs/backtester/B0-onion-layout/spec.md) |
| `mt5` service: terminal under Wine, demo login, health check | [B0-mt5-terminal](../docs/specs/backtester/B0-mt5-terminal/spec.md) |
| Bridge, broker profiles, `bt mt5 smoke` / `info` | [B0-mt5-bridge](../docs/specs/backtester/B0-mt5-bridge/spec.md) |
| History depth, data sources, `bt mt5 depth` | [B0-data-sources](../docs/specs/backtester/B0-data-sources/spec.md), [guide](../docs/guides/data-sources.md) |
| Deploy and ops scripts, health endpoint, spike MT5 endpoints, MCP, server bootstrap | [B0-deploy-skeleton](../docs/specs/backtester/B0-deploy-skeleton/spec.md) |
| `bt run`, accounts, run folder, summary, `bt.sh` | [B1-walking-skeleton](../docs/specs/backtester/B1-walking-skeleton/spec.md) |
| Run endpoints, web run viewer | [B1-minimal-chart](../docs/specs/backtester/B1-minimal-chart/spec.md) |
| Datasets, `bt data`, instrument specs, `refdata` service | [B1-reference-data](../docs/specs/backtester/B1-reference-data/spec.md) |
| M1 cache, bars above M1, trading calendar, short history, data quality, `bt data refetch` | [B1-market-data](../docs/specs/backtester/B1-market-data/spec.md) |
| Strategy configs and types, parameter schemas, steps, chart elements | [B1-strategy-sdk](../docs/specs/backtester/B1-strategy-sdk/spec.md) |
| Orders, M1 fill model, order and signal records, golden and property tests | [B1-execution](../docs/specs/backtester/B1-execution/spec.md) |
| Spread, commission, slippage, swaps, margin | [B1-costs-margin](../docs/specs/backtester/B1-costs-margin/spec.md) |
| Metrics, `record_sha256`, `bt rerun`, run index, `bt runs`, `bt tiers`, backups | [B1-run-store](../docs/specs/backtester/B1-run-store/spec.md) |
| Run memory estimate and warning, `RUN_MEMORY_MIB`, `bt.sh` exit 137 | [B1-run-memory-warning](../docs/specs/backtester/B1-run-memory-warning/spec.md) |
| `margin_zone_e50` type, MT5 ZigZag indicator, broker `daily_close`, `cme_margins`, `bt data convert cme-margins` | [B1-mz-e50-core](../docs/specs/backtester/B1-mz-e50-core/spec.md) |
| `margin_zone_e50` version 2: parameter `chain` (run D), `<symbol>_d.json` configs | [B1-mz-e50-chain](../docs/specs/backtester/B1-mz-e50-chain/spec.md) |
| Shared SMA and ATR, session and volatility filters, `risk` modes and `size`, exit parts, `bt new-type`, `*_parts.json` and `*_c_money.json` configs | [B1-shared-parts](../docs/specs/backtester/B1-shared-parts/spec.md) |
| Strategy and run lists, chart by range, orders and equity, Runs page, run viewer with legend, languages and theme, public read-only `proxy` | [B2-run-viewer](../docs/specs/backtester/B2-run-viewer/spec.md) |
| Run log (`log.parquet`), paged run tables, key stats, tabs and Run details, phone layout, deleting a run | [B2-run-panels](../docs/specs/backtester/B2-run-panels/spec.md) |
| Merged trade markers per bar, trade tooltip, refused-orders strip and `refused_orders` on the run answer | [B6-crowded-markers](../docs/specs/backtester/B6-crowded-markers/spec.md) |
| Row and ‹ › jumps on the chart: padding by the run's highest timeframe, counted along the bars, one placement | [B6-chart-jumps](../docs/specs/backtester/B6-chart-jumps/spec.md) |
| Table pager above the rows, newest-first `sort` on trades, orders and signals, chart bar click to its Trades row, ‹ › moving the row highlight | [B6-table-navigation](../docs/specs/backtester/B6-table-navigation/spec.md) |
| One paint per action: jumps, Whole run, − and + land once on their own answer, held chart answers and table pages, the other order preloaded, placeholder rows on a flip | [B6-one-paint](../docs/specs/backtester/B6-one-paint/spec.md) |
| Data page: cached months, gaps and outliers per symbol, reference datasets and versions; quality check on Arrow columns | [B2-data-view](../docs/specs/backtester/B2-data-view/spec.md) |
| Jobs: `/api/v1/jobs` queue, `worker` service, memory budget, run reuse, `Idempotency-Key`, job webhook | [B4-jobs](../docs/specs/backtester/B4-jobs/spec.md) |
| Public API: run search, summary, comparison, config read, job overrides, `X-Requester`, job list, event feed and webhook, `contract/v1.json` | [B4-api](../docs/specs/backtester/B4-api/spec.md) |
| MCP tools over the public API, dataset reads in `v1.json`, `contract/mcp-v1.json`, the `trading` network | [B4-mcp](../docs/specs/backtester/B4-mcp/spec.md) |
| Launch form, job page and Jobs block, rerun from the UI, Save as config…, the `saved-strategies` volume | [B4-launcher](../docs/specs/backtester/B4-launcher/spec.md) |
| Fixes: Launch rows (type default, Undo edit / Set to default, fixed fields), `margin_zone_e50` default datasets, equity panes on every bar, Data page rows open on click, top bar on phones | [fixes-2026-12-13](../docs/specs/backtester/fixes-2026-12-13/spec.md) |
| `check.sh` tiers, test pyramid | [test-time-budgets](../docs/specs/agent-workflow/test-time-budgets/spec.md) |

How the project is built and its building blocks: [main-spec](../docs/specs/backtester/main-spec.md).

## Layout

- `src/backtester/`: four layers, outermost first: `entrypoints` (CLI `cli*.py`, `api*.py`, `mcp_server.py`, the `refdata` and `backup` services), `adapters` (`mt5/` bridge client, `storage/` Parquet, SQLite and files), `app` (use cases such as `backtest.py`, `engine.py`), `domain` (`market`, `execution`, `strategy`, `metrics`, `runs`, `refdata`). The import-linter `layers` contract enforces the direction.
- `mt5bridge/`: the `mt5` image: Wine, Windows Python, `bridge.py`, `mt5ctl.py`, health check.
- `brokers/<id>.json`: broker profiles; the only one is `metaquotes-demo.json`.
- `strategies/<type>/<name>.json`: strategy configs, copied into the image. `datasets/<name>.json`: dataset definitions.
- `templates/strategy_type.py.tmpl`: the type `bt new-type` writes; rules for adding a type in the `strategy-type` skill.
- `web/`: the run viewer (React, Vite); rules in the `react-spa` skill.
- `deploy/`: `bootstrap.sh`, `lib.sh`, `targets/<target>.env` (git-ignored) and `*.env.example`.
- `tests/`: pytest; `golden/` golden cases, `bin/` fake `docker` and `ssh`, `fakes.py` and `fake_mt5.py` for code that talks to the bridge.
- Runtime data, in Docker volumes: `data/price-cache/` (M1 months), `data/datasets/` (dataset versions), `data/db/backtester.sqlite3` (accounts, run index, snapshots), `runs/<run_id>/` (stored runs). Don't edit by hand.

## Services

```mermaid
flowchart LR
  subgraph mt5c["mt5 container"]
    term["terminal64.exe (Wine)"] --- bridge["bridge.py :8100"]
  end
  app["app: bt (docker compose run)"] -->|"JSON over HTTP"| bridge
  api["api: REST, /mcp, web UI :8000"] -->|"JSON over HTTP"| bridge
  refdata["refdata: daily specs snapshot,<br/>calendar rebuild"] --> bridge
  backup["backup: daily restic"] --> vols
  worker["worker: jobs, one child per job"] -->|"JSON over HTTP"| bridge
  worker --> vols
  worker -->|"event webhook"| agents["AGENTS_WEBHOOK_URL"]
  app --> vols[("volumes: price-cache, datasets,<br/>db, runs, mt5-terminal")]
  api -->|"runs, price-cache, datasets read-only;<br/>db opened read-only"| vols
  client["browser, MCP client"] -->|"SSH tunnel to 127.0.0.1:8000"| api
  public["browser, phone"] -->|"HTTPS :443, GET and HEAD"| proxy["proxy: Caddy, when PUBLIC_HOST is set"]
  proxy -->|"allowlisted paths"| api
  agentsc["agents containers"] -->|"trading network: backtester:8000"| api
```

- `mt5`: the one MT5 terminal, logged in to a demo account from the target file. The bridge answers only on the compose network, never published; debug VNC on `127.0.0.1:5900`. Reading full history depth (`MaxBars=11000000`) costs about 2.5 GiB of memory while it runs.
- `api`: REST under `/api/v1`, MCP over Streamable HTTP at `/mcp`, the web UI on every other path. Published on `127.0.0.1:${API_PORT}`.
- `refdata`: instrument specs snapshot daily at 00:30 UTC, then a trading calendar rebuild when due.
- `worker`: runs the queued jobs of `POST /api/v1/jobs`, up to `JOB_WORKERS` at once, each as a child process `python -m backtester.entrypoints.job_run`; requeues the jobs it finds `running` at start; pushes stored events to `AGENTS_WEBHOOK_URL` from its saved cursor and deletes events older than 30 days once an hour. Health: `python -m backtester.entrypoints.worker --health` (heartbeat under 60 s old). Starts after `mt5` is healthy and is not restarted with it.
- `backup`: only when `BACKUP_DIR` is set; daily at 03:00 `Europe/Kyiv`.
- `proxy`: only when `PUBLIC_HOST` is set (compose profile `public`); Caddy on ports 80 and 443 of every interface, certificate in the `caddy-data` volume, rules in `deploy/Caddyfile`. Healthy once a certificate for `PUBLIC_HOST` is on disk.
- `app`: no daemon; `bt` runs in it through `./bt.sh`.

## API

Read-only except deleting a run, saving a config and the job endpoints; full shapes and errors in the linked specs. The API reference will be generated from the OpenAPI schema (B4.15).

- `GET /api/v1/health`: 200 while the bridge answers, the terminal is connected and the account is demo; 503 with a `reason` otherwise. The `api` health check uses it ([B0-deploy-skeleton](../docs/specs/backtester/B0-deploy-skeleton/spec.md)).
- `GET /api/v1/mt5/account`, `GET /api/v1/mt5/price?symbol=<s>`: spike endpoints; B4 may replace them.
- `/mcp`: 14 tools, each over one `/api/v1` endpoint; the job's requester is the MCP request's `X-Requester` header. Add it through a tunnel: `claude mcp add --transport http backtester http://127.0.0.1:8000/mcp --header "X-Requester: <id>"`; on the `trading` network: `http://backtester:8000/mcp` ([B4-mcp](../docs/specs/backtester/B4-mcp/spec.md)).
- `GET /api/v1/strategy-types`: each type with its config JSON Schema ([B1-strategy-sdk](../docs/specs/backtester/B1-strategy-sdk/spec.md)).
- `GET /api/v1/runs/{run_id}`, `/trades`: a stored run's record and metrics, and trades ([B1-minimal-chart](../docs/specs/backtester/B1-minimal-chart/spec.md)).
- `GET /api/v1/strategies`, `GET /api/v1/runs?type&strategy&limit&offset`: strategy types with tiers, and the indexed runs, from the run index ([B2-run-viewer](../docs/specs/backtester/B2-run-viewer/spec.md)).
- `GET /api/v1/runs/{run_id}/chart?from&to`, `/orders?type=…`, `/equity`: chart bars and elements of a time range at a timeframe the server picks, order rows as columns, the equity curve ([B2-run-viewer](../docs/specs/backtester/B2-run-viewer/spec.md)).
- `GET /api/v1/runs/{run_id}/trades`, `/orders`, `/signals`, `/log?level` with `limit&offset`: one page and the row `total`; `/trades`, `/orders` and `/signals` also take `sort=asc|desc` ([B6-table-navigation](../docs/specs/backtester/B6-table-navigation/spec.md)); the run answer adds `quality` ([B2-run-panels](../docs/specs/backtester/B2-run-panels/spec.md)). It also adds `refused_orders`, the `rejected` order events counted per reason ([B6-crowded-markers](../docs/specs/backtester/B6-crowded-markers/spec.md)).
- `DELETE /api/v1/runs/{run_id}`: removes the run's index row and folder; `GET /api/v1/access`: `{"writes": true}`. Both only through the SSH tunnel: the public `proxy` refuses `DELETE` and does not pass `/api/v1/access` ([B2-run-panels](../docs/specs/backtester/B2-run-panels/spec.md)).
- `GET /api/v1/data/prices?profile`, `/api/v1/data/prices/{profile}/{symbol}`, `…/gaps` and `…/outliers` with `limit&offset`, `/api/v1/data/datasets`, `/api/v1/data/datasets/{name}/{scope}`: the price cache and reference datasets, read only, never from MT5; `api` checks every symbol in the background at start and keeps the results until a month or calendar version changes ([B2-data-view](../docs/specs/backtester/B2-data-view/spec.md)).
- `POST /api/v1/jobs` (optional `Idempotency-Key` header), `GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel`: queue a backtest of a saved strategy config, read its status and run link, cancel it; only through the SSH tunnel, the public `proxy` answers 404 ([B4-jobs](../docs/specs/backtester/B4-jobs/spec.md)).
- `GET /api/v1/strategies/{type}/{name}`, `GET /api/v1/runs` with `symbol&timeframe&requester&from&to&created_after&mode&status&sort`, `GET /api/v1/runs/{run_id}/summary?since`, `GET /api/v1/runs/compare?ids`: a stored config, run search, a run's summary and a comparison of 2–10 runs ([B4-api](../docs/specs/backtester/B4-api/spec.md)).
- `POST /api/v1/jobs` takes `overrides` and the `X-Requester` header; `GET /api/v1/jobs?status&requester&limit&offset`, `GET /api/v1/events?after&type&limit`: the job list and the event feed, only through the SSH tunnel ([B4-api](../docs/specs/backtester/B4-api/spec.md)).
- `POST /api/v1/strategies/{type}/{name}`: save a config; `DELETE /api/v1/jobs/{job_id}`; jobs from `config` or `rerun_of`. Tunnel only ([B4-launcher](../docs/specs/backtester/B4-launcher/spec.md)).
- `contract/v1.json`: the agent-facing subset of the schema, frozen as v1. `uv run python -m backtester.entrypoints.contract` compares it with the API; `--write` rewrites it after additions and refuses a breaking change ([B4-api](../docs/specs/backtester/B4-api/spec.md)). The same command checks and rewrites `contract/mcp-v1.json`, the MCP tool set (names, input schemas, annotations), and `--write` writes neither file when either breaks ([B4-mcp](../docs/specs/backtester/B4-mcp/spec.md)).
- Logs: one JSON line per request on stdout; library logs as JSON on stderr.

## Env vars

In `deploy/targets/<target>.env`: copy `<target>.env.example`, `chmod 600`. The scripts read it as `KEY=VALUE` lines, never as shell code, and never print a secret.

- `DOCKER_CONTEXT`: `default` for `local`; required for any other target, created by `deploy.sh` with host `ssh://$SSH_TARGET` when missing.
- `SSH_TARGET`: an alias in `~/.ssh/config`; required for any target but `local`.
- `API_PORT`: host port of the API on `127.0.0.1`, default 8000. `WAIT_TIMEOUT`: seconds `deploy.sh` waits for healthy services, default 300.
- `WEB_BASE_URL`: base of the run links `bt` prints and the API answers: `https://<PUBLIC_HOST>` where `PUBLIC_HOST` is set, else `http://localhost:8000`. Required.
- `PUBLIC_HOST`: optional host name (`<server-ip>.sslip.io` on `server`, empty on `local`); turns on the `proxy` service and opens 80 and 443.
- `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`: the demo account; all required. `local` and `server` use different demo accounts. The `app` service never gets `MT5_PASSWORD`.
- `RUN_MEMORY_MIB`: optional; the memory in MiB one `bt run` or `bt rerun` may use on the target (8192 on `local`, 2300 on `server`). `bt` warns before a run estimated above it and waits while other runs and jobs hold the memory; empty or missing means no check for `bt`. Required by the `worker`, which does not start without it.
- `JOB_WORKERS`: jobs run at once, default 2 (4 on `local`). `JOB_TIMEOUT_S`: seconds a job may compute after its bars are loaded, default 900.
- `AGENTS_WEBHOOK_URL`: optional; the worker `POST`s each stored event there (three tries). Empty means no webhook.
- `BACKUP_DIR`: optional absolute host path outside the Docker root folder; turns on the `backup` service. `RESTIC_PASSWORD`: required with it.

Set by `compose.yaml`, the image or `./bt.sh`, not in the target file: `MT5_BRIDGE_URL` (`http://mt5:8100`), `BT_BROKERS_DIR` (`brokers`), `BT_CACHE_DIR` (`data/price-cache`), `BT_DB_PATH` (`data/db/backtester.sqlite3`), `BT_RUNS_DIR` (`runs`), `BT_DEFINITIONS_DIR` (`datasets`), `BT_DATASETS_DIR` (`data/datasets`), `BT_SAVED_STRATEGIES_DIR` (`data/saved-strategies`, read by `backup`), `BT_WEB_DIST` (`web/dist`), `BT_TIMEZONE` (IANA zone for shown times, UTC when unset), `APP_VERSION` (image tag), `API_SELF_URL` (`http://127.0.0.1:8000`), `BT_TIER_N` (default 10); for `backup`: `BT_RESTIC`, `RESTIC_REPOSITORY` (`/backup`), `BT_BACKUP_DIR` (`/tmp/backup`). Paths are relative to `/app` in the image, where the volumes mount.

## `bt` commands

Run on the deployed image with `./bt.sh <target> <command>`, or by hand: `docker --context <DOCKER_CONTEXT> compose --env-file deploy/targets/<target>.env run --rm -T app bt <command>`. `./bt.sh` passes the caller's time zone as `BT_TIMEZONE`. It reads configs from the image (`/app/strategies`), so a new or edited config needs `./deploy.sh <target>` first, or the old one runs without a warning. Run folders live in the `runs` volume, not on the host: read one with `docker exec backtester-api-1 ls /app/runs/<id>/`.

```mermaid
flowchart LR
  cfg["strategies/&lt;type&gt;/&lt;name&gt;.json"] --> uc["bt run (app/backtest.py)"]
  uc --> cache[("M1 price cache")]
  uc -->|"only for missing specs or M1 months"| term["bridge"]
  uc --> ds[("datasets: instrument_specs,<br/>trading_calendar, listed")]
  cache --> bars["bars per timeframe, steps"] --> eng["engine: strategy, M1 broker,<br/>costs, margin"]
  eng --> runs[("runs/&lt;run_id&gt;/")]
  runs --> idx[("SQLite run index")]
```

- `run <config> [--from D] [--to D] [--seed N] [--accept-short-history] [--requester ID]`: a stored run; prints a summary and its link. Exit 0 done, 1 error, 3 short history, 143 SIGTERM. Example: `./bt.sh local run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31`.
- `rerun <run_id> [--set field=value]… [--from] [--to] [--seed] [--requester] [--accept-short-history]`: a new run from a stored run's config and data versions.
- `runs [filters]`, `runs reindex`, `tiers`: list indexed runs, rebuild the index from the run folders, count runs per strategy.
- `data import <dataset> <file or -> [--profile ID]`, `data list [<dataset>]`, `data snapshot-specs`, `data infer-calendar`, `data refetch <symbol> --from YYYY-MM --to YYYY-MM`. `-` reads stdin, so `./bt.sh server data import vix - < vix.csv` imports a file from your machine. Run `refetch` after a fresh terminal volume (`docs/guides/data-sources.md` 1.3). The first `infer-calendar` on an empty cache takes about an hour on the server.
- `data convert cme-margins <pdf>…`: prints the `cme_margins` CSV from CME's margin PDFs. They are downloaded by hand into `data/sources/cme/margins/` (`docs/guides/data-sources.md` 4.2), so run it on your machine: `uv run bt data convert cme-margins data/sources/cme/margins/*.pdf | ./bt.sh server data import cme_margins -`.
- `new-type <name>`: development command, in a source checkout only (`uv run bt new-type <name>`, not `bt.sh`): writes a type built from the shared parts, `strategies/<name>/example.json` and a golden case, and prints the command that writes its golden result.
- `mt5 smoke [--symbol EURUSD]`: proves the path end to end, including one demo order of minimum volume that it opens and closes (magic `990001`). `mt5 info`: account, profile symbols and a server-time check. `mt5 depth`: history depth per symbol and timeframe; run it twice after a start, a full read takes 6–9 min.

A run folder holds `record.json`, `metrics.json`, `equity.parquet`, `trades.parquet`, `orders.parquet`, `signals.parquet`, `bars.parquet`, `elements.parquet` and `quality.json`. Compare two runs on a target: `docker --context <ctx> compose --env-file deploy/targets/<target>.env run --rm --no-deps --entrypoint sha256sum app runs/<id1>/metrics.json runs/<id2>/metrics.json`. Nothing deletes a run folder.

## Web UI (`web/`)

- `/strategies` lists strategy types, strategies and runs, with a Jobs block; a run opens at `/runs/<run_id>`, the link `bt run` prints. `/launch` starts a backtest, `/jobs/<job_id>` follows it (tunnel only). `?lang=en|ru` picks the language; the top bar switches language and theme. Stack: React 19, TypeScript, Vite, TanStack Query, React Router, shadcn, Lightweight Charts 5; versions pinned in `web/package.json`.
- In `web/`: `npm ci` (once, and after `package-lock.json` changes); `npm run dev` (dev server, `/api` proxied to `http://127.0.0.1:8000`); `npm run build` (into `web/dist`); `npm run test` (Vitest); `npm run e2e` (Playwright against `tests/e2e_app.py` on port 8765; needs `npm run build` first; `./check.sh --full` runs the whole suite); `npm run check` (Biome, `tsc`, Vitest, schema check).
- After an API change: `uv run python -m backtester.entrypoints.openapi > web/openapi.json`, then `npm run gen:api` in `web/`. A stale schema fails `tests/test_openapi_schema.py` and `npm run check:api`; a changed agent-facing operation also needs `uv run python -m backtester.entrypoints.contract --write` (`tests/test_contract.py`).
- The app image builds the UI in a `node:22-slim` stage and copies only `web/dist`; it has no Node.

## Deploy and ops

Run from `backtester/`; `<target>` is `local` or `server`. Each script prints every `docker` command to stderr before it runs it. Behaviour in [B0-deploy-skeleton](../docs/specs/backtester/B0-deploy-skeleton/spec.md) and, for backups, [B1-run-store](../docs/specs/backtester/B1-run-store/spec.md); how-to in the `deploy-ops` skill.

- `./deploy.sh <target>`: builds or reuses image tags (`backtester-app:<commit short SHA>`, `backtester-mt5:<tree hash of mt5bridge/>`), starts every service on its `current` tag, waits for health, prunes to 3 tags per image and ends with `status.sh`. Any target but `local` refuses uncommitted changes; `local` deploys them as `<tag>-dirty`. A commit that doesn't touch `mt5bridge/` leaves `mt5` running. It creates the external Docker network `trading` when missing and never changes or removes it; `api` (alias `backtester`) and `worker` join it, with no published port. On failure it prints `compose ps` and the last 100 log lines and leaves the containers running.
- `./status.sh <target>`: image tags, each service's state and health, the health body, disk use, and the last backup. Exit 0 only when `mt5`, `api` and `refdata` (and `backup` and `proxy` when on) are healthy.
- `./logs.sh <target> [service] [--since <duration>]`: last 200 lines, then follows.
- `./stop.sh <target>`: stops every container of the project; removes no container or volume. No script removes a volume.
- `./backup.sh <target>`: one backup now. `./restore.sh <target> <snapshot|latest> <dir>`: restores into an empty folder outside the volumes and checks the database. B1.30 counts as met once a restore has worked on `server`.
- `deploy/bootstrap.sh server`: hardens the server once, safe to rerun: Docker, log limits, SSH without passwords, ufw allowing only `22/tcp`, `80/tcp` and `443/tcp`, swap, clock sync. It refuses when the SSH user has no key.
- Look at the terminal: `vncviewer 127.0.0.1:5900` or `remmina -c vnc://127.0.0.1:5900`, through the tunnel on the server.
- Server access: run links open over HTTPS at `https://<PUBLIC_HOST>/` (read-only: the UI and the run and strategy reads; every other method is 405 and every other `/api/` path or `/mcp` is 404). Other published ports bind to `127.0.0.1`. The full API and MCP: `ssh -L 8000:127.0.0.1:8000 vultr-trading-app` (use e.g. `18000:127.0.0.1:8000` while the local stack holds 8000). VNC: `ssh -L 5900:127.0.0.1:5900 vultr-trading-app`.
- SSH alias, in `~/.ssh/config` on the admin's machine. The `Control*` lines reuse one connection for all the `docker --context server` calls of a deploy (0.3 s per call instead of 1.9 s):

  ```
  Host vultr-trading-app
      HostName <server IP>
      User trading
      IdentityFile ~/.ssh/<key>
      IdentitiesOnly yes
      ControlMaster auto
      ControlPath ~/.ssh/cm-%r@%h:%p
      ControlPersist 10m
  ```

  If the server's SSH settings change, close the old connection with `ssh -O exit vultr-trading-app`.

Never print `docker compose config`: it shows the password.

## Checks and tests

- `./check.sh`: ruff, ruff format, `lint-imports`, the tests marked neither `slow` nor `mt5`, and `npm run check` in `web/`, which runs in the background beside them and is reported after pytest (budget 50 s). `./check.sh --full` adds the `slow` tests, then `npm run build` and the whole Playwright suite in `web/`, one after the other (budget 500 s). Over budget, or a fast test phase over 0.2 s, prints a `WARN` line and still exits 0. A test is `slow` when it starts a process or server, opens a socket, waits on a real timeout or computes over 0.2 s on inputs it cannot shrink.
- `uv run pytest -m mt5`: container tests; need `deploy/targets/local.env`, take a few minutes, and delete and recreate the `backtester_mt5-terminal` volume. One of them places a demo order and skips while the market is closed.
- Golden results: `tests/golden/<type>/case/` and one expected result per type version and engine version. After raising a type's version, or the engine version when that changes an unchanged type's result: `uv run python tests/golden.py write <type>`.
- Script tests run the deploy and ops scripts in a git copy of the project with a fake `docker` and `ssh` (`tests/bin/`), never against real Docker or the server.
