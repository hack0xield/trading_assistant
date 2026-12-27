# Architecture

The product and its overall structure: projects and module boundaries, contracts, data flow, tech stack and invariants. ID prefix: **ARCH** (cite as `ARCH-3.1`). Feature details live in `specs/`; requirements in [product.md](product.md) (BIZ) and [product-backtester.md](product-backtester.md) (BTS). Docs layout and conventions: [README.md](README.md).

## 1. Projects and boundaries

```mermaid
flowchart LR
    TR["Trader"] -- "chat app, HTTPS" --> PX["proxy<br/>Caddy, 80 and 443"]
    PX -- CHAT_HOST --> AG["assistant<br/>own agent loop on the Claude API"]
    AD["Founder"] -- "web UI, bt CLI" --> BT
    AG -- "REST API / MCP" --> BT["backtester"]
    BT -- bridge --> MT5["MT5 terminal under Wine<br/>one demo account"]
    AG -- "read-only, investor password" --> SRC["account monitoring source (A0.4)"]
    BT --> UI["web UI<br/>run links with run ID"]
    ANY["Anyone with the link"] -- PUBLIC_HOST --> PX
    PX -- PUBLIC_HOST --> UI
```

- **1.1** Two standalone Python projects, each with its own dependencies, tests, Docker setup and deploy.
- **1.2** **`backtester`**: runs MT5 on the server, executes strategies (historical backtests and live demo trading), holds strategy configs, serves the web UI, exposes an API and MCP.
- **1.3** **`assistant`**: the assistant: our own agent loop on the Claude API, with a login and a web chat app, in one Python service; OpenClaw is dropped (`A0-runtime` D-1, D-2). Traders are kept apart in its code: every chat, message and usage record is keyed by the logged-in trader's ID, and chats live in its SQLite (D-2, D-8). Production model calls go straight to Anthropic, never through a gateway such as OpenRouter (D-5), and every model call is recorded in its usage ledger (D-7). Each trader has a monthly budget in USD, counted from that ledger by calendar month in UTC; when it is used up, only chat calls stop (`A1-runtime-limits` D-1, D-2). Uses `backtester` only through its API/MCP. Named `agents` until 2026-12-24; `done` specs and the `AGENTS_WEBHOOK_URL` setting keep that name.
- **1.4** `backtester` is built first and works fully on its own, before `assistant` exists.
- **1.5** More projects may be added later (e.g. website/billing).
- **1.6** `assistant` never imports `backtester` code; the only link is the contract in §5. Why: the founder validates strategies before the assistant exists (BTS-1.25), and the assistant needs backtests and run links, not MT5 or the engine.
- **1.7** Repo layout:

```
v2/
├── docs/                architectural spec, roadmaps, feature specs (docs/README.md §1)
├── backtester/          project 1
├── assistant/           project 2
└── proxy/               the public HTTPS proxy (1.8)
```
- **1.8** **`proxy`**: a third standalone project, no Python package, that owns ports 80 and 443 on a target: one Caddy that serves `PUBLIC_HOST` for `backtester` and `CHAT_HOST` for `assistant`, with its own compose file, scripts and target file, so neither app's stop or failed deploy takes the other's address down. It imports neither app (`A0-skeleton` D-1).

## 2. Tech stack and common rules

- **2.1** Python 3.12, `uv` for dependencies, `ruff` for lint/format, `pytest` for tests.
- **2.2** Configs validated with `pydantic`.
- **2.3** Each project runs in Docker Compose.
- **2.4** Secrets (MT5 logins, API keys) live in per-target `.env` files, never in git.
- **2.5** Every stage ends deployed and running on the server, not only locally.
- **2.6** `backtester`: FastAPI for REST, MCP over the same API, SQLite as its database, Parquet for the price cache (B1.1, B4.1, B4.5). Runs are stored as `runs/<run_id>/` folders, which are the source of truth: a backtest's folder is written once; a live or signal run's folder exists from its start, grows while it runs and changes no more once it ends, and the index lists it from its start with `mode` and `status` (B3-live-runner D-1); only a rename (Save as config… from a run or its job) replaces `record.json`, changing its name, its config's period and their hashes, in one transaction with the run's index row (run-origin-2026-12-13 D-3); a drift check's replay is a stored backtest whose record names the run it replays, never counted in tiers, used as a strategy's newest backtest or reused for a request that is not a replay (B3-drift-check D-2); the SQLite `runs` table is an index derived from them and rebuilt by `bt runs reindex` (B1-run-store D-1).
- **2.7** **[P]** `backtester` web UI: a React single-page app served by `backtester`, using the REST API (4.7).

## 3. MT5

- **3.1** Only **one MT5 instance** runs on the server. Running several MT5 instances on one server is not possible.
- **3.2** That instance is logged in to **one demo account**, used for live strategy testing.
- **3.3** The same instance is the source of historical data for backtests.
- **3.4** So there are no per-user or per-account MT5 terminals.
- **3.5** The official `MetaTrader5` package is Windows-only. The terminal and that package run under Wine; Linux-side code reaches them through a bridge (B0.3) and never imports `MetaTrader5`.
- **3.6** History is read from the local Parquet cache, and only missing bars are fetched, to keep load off the terminal (B1.1).
- **3.7** Traders' own accounts need a separate read-only source, such as a cloud MT5 API (A0.4). It is Myfxbook, on its free tier, reading an account from its investor password (`A0-account-source` D-1, D-3).
- **3.8** Strategies share the demo account; each one's orders carry its own ID (B3.3).
- **3.9** The bridge is our own JSON-over-HTTP server in Wine Python inside the `mt5` container, with a fixed list of operations, on port 8100 of the compose network only, never published (B0-mt5-bridge D-1). It passes calls to `MetaTrader5` one at a time behind one lock, since the package is not thread-safe and its clients are separate processes (B0-mt5-bridge D-9). It never starts a terminal: it connects only after the supervisor reports the terminal running and exits when it loses it (B0-mt5-bridge D-10).
- **3.10** The bridge is broker-agnostic: raw server times and broker symbol names. The Linux-side client converts both through the broker profile, `backtester/brokers/<id>.json`, picked by the server the account is logged in to; every run records its profile (B0-mt5-bridge D-2, D-3). A profile may set `daily_close`, the broker's rollover as an IANA zone and `HH:MM`, which a strategy reads through its context beside the server time rule (B1-mz-e50-core D-2, D-10). `bt run` takes the account from the target (`MT5_LOGIN`, `MT5_SERVER`) and its profile from SQLite, where a new account is stored with the profile of its server, so a fully cached run needs no terminal; before its first bridge request it checks that the terminal is logged in to that account (B1-walking-skeleton D-3).
- **3.11** The bridge refuses every order write (`open`, `close`, `place`, `modify`, `cancel`, `stops`) unless the account is a demo account, checked before every order, on top of the core check (7.2; B0-mt5-bridge D-5, B3-live-runner D-3). A live run keeps its pending orders, stop losses and take profits on MT5 as real orders, each carrying the run's magic number; order rules MT5 has none for (groups, cancel on touch) are applied by the run when it reads the fill (B3-live-runner D-3). A run's `account.mode` is `netting` (one combined position, the default) or `hedging` (each entry fill its own position with its own stops); a hedging live run backs each position with one MT5 position, matched by ticket on a restart (B1-independent-positions D-1, D-8).

## 4. `backtester` structure

```mermaid
flowchart LR
    CFG["strategies/&lt;type&gt;/&lt;name&gt;.json"] --> RUN["runner<br/>strategy class"]
    MT5["MT5 bridge"] -- missing bars --> CACHE["Parquet cache<br/>versioned snapshots"]
    CACHE --> RUN
    REF["reference datasets"] --> RUN
    RUN --> STORE[("run folders<br/>runs/&lt;run_id&gt;/")]
    STORE -- derived --> INDEX[("SQLite run index")]
    STORE --> API["REST API"]
    API --> UI["web UI"]
    API --> MCP["MCP"]
```

- **4.1** Onion Architecture: layers `domain`, `app`, `adapters`, `entrypoints` in `backtester/src/backtester/`, with dependencies pointing inward to a pure core. Rules: the `onion-architecture` skill. Why: `backtester` talks to many outside systems (MT5 bridge, Parquet, SQLite, files, FastAPI, MCP), and the core must be testable without MT5 or Wine. Rejected: generic API → service → repository layering.
- **4.2** An import-linter `layers` contract runs with lint, and a violation fails it (B0.8). A failing contract means the code moves, not the contract.
- **4.3** Wiring happens only in `entrypoints`. Safety rules live in the core, so no wiring can skip them. A port is added only where two real implementations exist.
- **4.4** The same strategy class and config run in backtest, live and signal modes (B1.13, B3.1).
- **4.5** *Dropped 2026-12-05: the run storage layout is decided when B1 is planned.*
- **4.6** *Dropped 2026-12-05: the run storage layout is decided when B1 is planned.*
- **4.7** The web UI and MCP both go through the same REST API, so every UI action is also an API call and the assistant can use the same functions (BTS-1.29). Exception: MCP never exposes starting or stopping live and signal runs (5.2), and MCP never deletes runs (B2.14; `B2-run-panels` D-5). Starting a drift check's replay and reading its comparison are UI-only endpoints, outside the v1 contract and MCP (`B3-drift-check` D-5).

## 5. Contracts

- **5.1** The contract between `assistant` and `backtester` is the versioned OpenAPI schema, with contract tests in both projects (B4.15). The contract file `backtester/contract/v1.json` holds only the agent-facing subset of that schema, its operations and the event envelope; additions rewrite it, anything else needs `/api/v2` beside v1 (`B4-api` D-6). The MCP server is a thin layer over the same API (B4.5): each tool answers from one REST endpoint. Its tool set (names, descriptions, input schemas, annotations) is frozen as `backtester/contract/mcp-v1.json` under the same rules; anything but an addition or a description change needs an `mcp-v2` tool set beside v1 (`B4-mcp` D-1, D-4; descriptions: `A1-backtests-in-chat` D-9).
- **5.2** No authentication for now (7.1, BTS-1.30): every UI and API caller can do everything. Starting and stopping live and signal runs is never exposed through the `assistant` MCP access (B3.4, B4.5). Login with `user` and `admin` roles comes with more users (B5.7). Exception: `assistant` has a minimal login from the start, trader ID and password, with traders created by the admin through `asst`, since a public chat would let anyone spend model credits and isolation needs the trader ID (`A0-runtime` D-3).
- **5.3** Each request carries the trader ID that `assistant` got from the channel, and the run records it (B4.7).
- **5.4** Every run, historical or live, opens in the web UI from a link with its run ID in the path and no login. The assistant sends that link (B2.1, BTS-1.11).
- **5.5** `assistant` owns the economic calendar: it picks the source, fetches it and stores it for the morning brief and news warnings (A0.5). `backtester` holds no economic calendar; a strategy that needs past events imports them as an events dataset (B1.7.2, B1.9), and its spec picks their source (`B1-reference-data` D-1). The source is Forex Factory's free weekly feed (`A0-calendar` D-1, D-5).
- **5.6** Every message from `backtester` to `assistant` is an event: stored in SQLite with an integer ID in the order it becomes readable, kept 30 days (`trade_signal` and `strategy_signal` 24 h: a run folder's orders, signals and log are their lasting record, `B3-live-events` D-3), read with `GET /api/v1/events?after=` and pushed as the same JSON to the `assistant` webhook; `assistant` keeps the last ID it handled and drops repeats. Event types are open: a new type is not a breaking change, and consumers ignore types they don't know (B4.12, B4.19, `B4-api` D-2, `B3-live-events` D-3).

## 6. Deploy and run

- **6.1** One command deploys to any target: `./deploy.sh <target>`.
- **6.2** Targets are files: `deploy/targets/local.env`, `deploy/targets/server.env` (host, SSH user, paths, ports).
- **6.3** `local` installs on this machine; any other target installs over SSH on a remote server.
- **6.4** Deploy steps: build → copy/start containers → run health check → print status.
- **6.5** Remote deploy uses Docker contexts over SSH, so no container registry is needed at first.
- **6.6** Persistent volumes: MT5 terminal data, historical data cache, SQLite database, run results, dataset versions (B1-reference-data D-7), strategy configs saved from the UI (B4-launcher D-1).
- **6.7** Companion commands: `./status.sh <target>`, `./logs.sh <target>`, `./stop.sh <target>`, `./backup.sh <target>`, `./restore.sh <target> <snapshot|latest> <dir>` (B1-run-store D-8).
- **6.8** Server bootstrap script for a fresh machine (Docker, firewall, user).
- **6.9** `bt` runs in the Linux-side `backtester` image as the `app` service, `docker compose run --rm app bt …`, on the compose network, so the bridge stays unpublished (B0-mt5-bridge D-6). The same image runs the long-running `api` service: REST, health and MCP under `uvicorn` (B0-deploy-skeleton D-1), and the long-running `refdata` service: the daily instrument specs snapshot, healthy only after a snapshot within 25 h (B1-reference-data D-7, D-13), then the `trading_calendar` rebuild once the last ended month is not covered (B1-market-data D-10), the long-running `worker` service, which computes historical jobs from the SQLite `jobs` table, one child process per job (B4-jobs D-1), and the long-running `live` service, which runs every live and signal run from the SQLite `live_runs` table, one child process per run, and resumes them after a restart (B3-live-runner D-2). When the target file sets `BACKUP_DIR`, the same image also runs the long-running `backup` service (compose profile `backup`, uid 10001): a daily `restic` backup at 03:00 `Europe/Kyiv` into a repository at `BACKUP_DIR` on the host, outside the Docker volumes (B1-run-store D-7, D-10).
- **6.10** **[P]** Published ports bind to `127.0.0.1` on every target, except 80 and 443 of the `proxy` project (1.8), which publishes them where its target file sets `PUBLIC_HOST`, `CHAT_HOST` or both, with a Let's Encrypt certificate for each (`B2-run-viewer` D-2, `A0-skeleton` D-1). For `CHAT_HOST` it passes every request to `assistant` but `/api/health` and `backtester`'s webhook path `/api/webhooks/backtester`, which get 404 (`A1-backtests-in-chat` D-8). For `PUBLIC_HOST` it has two modes, picked by `PUBLIC_ACCESS` in `proxy`'s target file at deploy (`B6-open-access` D-1); `backtester`'s target file keeps `PUBLIC_HOST` for `WEB_BASE_URL` and its MCP host check. `open` passes every request to `api` unchanged, so every endpoint, writes and MCP included, is public. `read-only`, empty or absent passes only `GET` and `HEAD` for an allowlist of paths: the web UI, the run and strategy read endpoints (with a running run's update stream, `GET /api/v1/runs/{run_id}/stream`, passed unbuffered, `B3-live-view` D-2), `strategy-types` and the data endpoints `/api/v1/data` and `/api/v1/data/*` (`B2-data-view` D-2). In `read-only`, every write, MCP, health and the `mt5` endpoints stay private, so an endpoint a later spec adds stays private until that spec opens it. The founder reaches them through an SSH tunnel (`ssh -L 8000:127.0.0.1:8000 <ssh alias>`), since there is no login (5.2). Run links take their base from `WEB_BASE_URL` in the target file: `https://<PUBLIC_HOST>` where it is set, else `http://localhost:8000` (B1-minimal-chart D-5, `B2-run-viewer` D-2).
- **6.11** `backtester` and `assistant` meet on the external Docker network `trading`, which the `deploy.sh` of `backtester`, `assistant` and `proxy` each creates when missing and never changes, so each deploys alone and in any order (`A0-skeleton` D-5). `assistant` joins it as `assistant` (`http://assistant:8000`, `A0-skeleton` D-3), and `proxy` joins it to reach both apps. `backtester`'s `api` joins it as `backtester` (`http://backtester:8000`, REST and MCP), and `worker`, which sends the webhook, joins it so `AGENTS_WEBHOOK_URL` can name an `assistant` container. Nothing is published on the host for it (`B4-mcp` D-6).
- **6.12** The `server` target is one Vultr instance in London (`vhp-4c-8gb`, Ubuntu 26.04 LTS): 4 vCPU, 8192 MB RAM (the system sees 7418 MiB), 180 GB NVMe, 6 TB transfer a month (founder, 2026-12-26). `mt5`, `backtester`, `assistant` and `proxy` share it.

## 7. Invariants

- **7.1** Single user first, multi-user by design (BIZ-1.7). At first only the founder uses the product. Multi-user needs shape only overall architectural decisions, so more users can be added without a rewrite: module boundaries, contracts, the requester recorded with each run (5.3), and trader isolation in the assistant's own code (`A0-runtime` D-2). Features skip login, roles, per-user limits and per-user visibility until then (5.2, BTS-1.22, B5.7). The one per-user limit built before more users is each trader's monthly budget in `assistant` (`A1-runtime-limits` D-1).
- **7.2** Orders are placed only on our demo account. Live mode refuses to start on a non-demo account (B3.2). Investor-password access to traders' accounts is read-only (BIZ-1.4, BIZ-1.5).
- **7.3** Every strategy stat the assistant shows comes from a backtest result: quoted from a tool result, or computed by code from tool results with the code shown in the chat, never from the model (BIZ-3.5, BTS-1.1; `A1-autonomous-analysis` D-1, `A1-backtests-in-chat` D-6). Every other number in a reply is quoted from a tool result or computed by such code, never made up. It holds for everything we build and test: tools return only real results and our default instructions never estimate; what the model writes under a trader's own instructions is that trader's choice (`A1-settings` D-2).
- **7.4** Runs are reproducible and deterministic: each records the versions it ran on, and any randomness uses a stored seed (B1.25, B1.27). Lint fails when `domain` or `app` reads the clock or global randomness; time and seeds are passed in (B1-walking-skeleton D-8).
- **7.5** No strategy sees data from after the current bar, prices or reference data (B1.11, B1.15). The one exception: the earliest `instrument_specs` row also applies before its own date, and the run records that it did (B1-reference-data D-6).
- **7.6** Stored timestamps are UTC; MT5 server time is converted in one place (B1.2): the Linux-side bridge client, through the broker profile (3.10). Times shown to people are in their local time zone with the UTC offset, converted at display time: the web UI takes the zone from the browser, `bt` from `BT_TIMEZONE` (UTC without it) (B1-walking-skeleton D-1).
