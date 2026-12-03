# Architecture

The product and its overall structure: projects and module boundaries, contracts, data flow, tech stack and invariants. ID prefix: **ARCH** (cite as `ARCH-3.1`). Feature details live in `specs/`; requirements in [product.md](product.md) (BIZ) and [product-backtester.md](product-backtester.md) (BTS). Conventions: [README.md](README.md).

## 1. Projects and boundaries

```mermaid
flowchart LR
    TR["Trader"] -- chat app --> AG["agents<br/>OpenClaw (A0.2)"]
    AD["Admin"] -- "bt CLI, admin API" --> BT
    AG -- "REST API / MCP, user role" --> BT["backtester"]
    BT -- bridge --> MT5["MT5 terminal under Wine<br/>one demo account"]
    AG -- "read-only, investor password" --> SRC["account monitoring source (A0.4)"]
    BT --> PG["reports and live views<br/>public links /r/&lt;id&gt;"]
    ANY["Anyone with the link"] --> PG
```

- **1.1** Two standalone Python projects, each with its own dependencies, tests, Docker setup and deploy.
- **1.2** **`backtester`**: runs MT5 on the server, executes strategies (historical backtests and live demo trading), holds strategy configs, renders HTML reports, exposes an API and MCP.
- **1.3** **`agents`**: the assistant, on OpenClaw unless A0.2 picks another runtime. Uses `backtester` only through its API/MCP.
- **1.4** `backtester` is built first and works fully on its own, before `agents` exists.
- **1.5** More projects may be added later (e.g. website/billing).
- **1.6** `agents` never imports `backtester` code; the only link is the contract in §5. Why: the founder validates strategies before the assistant exists (BTS-1.25), and the assistant needs backtests, reports and calendar data, not MT5 or the engine.
- **1.7** Repo layout:

```
v2/
├── docs/                architectural spec, roadmaps, feature specs (docs/README.md §1)
├── backtester/          project 1
└── agents/              project 2
```

## 2. Tech stack and common rules

- **2.1** Python 3.12, `uv` for dependencies, `ruff` for lint/format, `pytest` for tests.
- **2.2** Configs validated with `pydantic`.
- **2.3** Each project runs in Docker Compose.
- **2.4** Secrets (MT5 logins, API keys) live in per-target `.env` files, never in git.
- **2.5** Every stage ends deployed and running on the server, not only locally.
- **2.6** `backtester`: FastAPI for REST, MCP over the same API, SQLite for the run index, Parquet for the price cache (B1.1, B1.28, B4.1, B4.5).

## 3. MT5

- **3.1** Only **one MT5 instance** runs on the server. Running several MT5 instances on one server is not possible.
- **3.2** That instance is logged in to **one demo account**, used for live strategy testing.
- **3.3** The same instance is the source of historical data for backtests.
- **3.4** So there are no per-user or per-account MT5 terminals.
- **3.5** The official `MetaTrader5` package is Windows-only. The terminal and that package run under Wine; Linux-side code reaches them through a bridge (B0.3) and never imports `MetaTrader5`.
- **3.6** History is read from the local Parquet cache, and only missing bars are fetched, to keep load off the terminal (B1.1).
- **3.7** Traders' own accounts need a separate read-only source, such as a cloud MT5 API (A0.4).
- **3.8** Strategies share the demo account; each one's orders carry its own ID (B3.3).

## 4. `backtester` structure

```mermaid
flowchart LR
    CFG["strategies/&lt;type&gt;/&lt;name&gt;.json"] --> RUN["runner<br/>strategy class"]
    MT5["MT5 bridge"] -- missing bars --> CACHE["Parquet cache<br/>versioned snapshots"]
    CACHE --> RUN
    REF["reference datasets"] --> RUN
    RUN --> DB[("SQLite: run index,<br/>jobs, live state, report IDs, API keys")]
    RUN --> FILES["runs/&lt;run_id&gt;/<br/>write-once"]
    FILES --> REP["HTML report /r/&lt;id&gt;"]
    DB --> REP
```

- **4.1** Onion Architecture: layers `domain`, `app`, `adapters`, `entrypoints` in `backtester/src/backtester/`, with dependencies pointing inward to a pure core. Rules: the `onion-architecture` skill. Why: `backtester` talks to many outside systems (MT5 bridge, Parquet, SQLite, files, FastAPI, MCP), and the core must be testable without MT5 or Wine. Rejected: generic API → service → repository layering.
- **4.2** An import-linter `layers` contract runs with lint, and a violation fails it (B0.8). A failing contract means the code moves, not the contract.
- **4.3** Wiring happens only in `entrypoints`. Safety rules live in the core, so no wiring can skip them. A port is added only where two real implementations exist.
- **4.4** The same strategy class and config run in backtest, live and signal modes (B1.13, B3.1).
- **4.5** Run storage is a hybrid. SQLite holds one row per run and is the only way to list and filter runs; it also holds jobs, live-run state, report IDs and API keys. Run files live under `runs/<run_id>/`, are written once and are never changed (B1.28). Why: runs are found by strategy, instrument, period or requester (BTS-1.9), and each run is a fixed record (BTS-1.10).
- **4.6** Find runs through the database, never by scanning folders. Schema migrations are versioned in the repo and run on start (B1.28.3). The SQLite file has a daily backup (B1.30).

## 5. Contracts

- **5.1** The contract between `agents` and `backtester` is the versioned OpenAPI schema, with contract tests in both projects (B4.15). The MCP server is a thin layer over the same API (B4.5).
- **5.2** API keys have two roles, `user` and `admin` (B4.4). Only admins start or stop live and signal runs (B3.4, B4.2). Admin tools are never exposed through the `agents` MCP access (B4.5).
- **5.3** Each request carries the trader ID that `agents` got from the channel, and the run records it (B4.7).
- **5.4** Reports and live views are self-contained single HTML pages at public links with long, unguessable IDs and no login (B2.1, B2.6, B3.9).
- **5.5** `backtester` owns the economic calendar dataset and serves it to `agents` through the API (B1.12, B4.14).
- **5.6** **[P]** `backtester` calls an `agents` webhook when a job finishes or a signal fires; the job status endpoint stays as a fallback (B4.12).

## 6. Deploy and run

- **6.1** One command deploys to any target: `./deploy.sh <target>`.
- **6.2** Targets are files: `deploy/targets/local.env`, `deploy/targets/server.env` (host, SSH user, paths, ports).
- **6.3** `local` installs on this machine; any other target installs over SSH on a remote server.
- **6.4** Deploy steps: build → copy/start containers → run health check → print status.
- **6.5** Remote deploy uses Docker contexts over SSH, so no container registry is needed at first.
- **6.6** Persistent volumes: MT5 terminal data, historical data cache, SQLite database, run results, reports.
- **6.7** Companion commands: `./status.sh <target>`, `./logs.sh <target>`, `./stop.sh <target>`.
- **6.8** Server bootstrap script for a fresh machine (Docker, firewall, user).

## 7. Invariants

- **7.1** Multi-user from day one: each trader's accounts, rules and memory are isolated (BIZ-1.2). The founder-only first rollout (A1.3) is a rollout step, not a design shortcut. Trader isolation is a gate on choosing the agent runtime (A0.2). Rejected: build for the founder alone, then add multi-user support. Exception for now: all runs are visible to all traders (BTS-1.22).
- **7.2** Orders are placed only on our demo account. Live mode refuses to start on a non-demo account (B3.2). Investor-password access to traders' accounts is read-only (BIZ-1.4, BIZ-1.5).
- **7.3** Every stat the assistant shows comes from a backtest result, never from the model (BIZ-3.5, BTS-1.1).
- **7.4** Runs are reproducible and deterministic: each records the versions it ran on, and any randomness uses a stored seed (B1.25, B1.27).
- **7.5** No strategy sees data from after the current bar, prices or reference data (B1.11, B1.15).
- **7.6** Stored timestamps are UTC; MT5 server time is converted in one place (B1.2).
