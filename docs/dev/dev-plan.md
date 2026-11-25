# Development Plan

## 1. Projects

- **1.1** Two standalone Python projects, each with its own dependencies, tests, Docker setup and deploy.
- **1.2** **`backtester`**: runs MT5 on the server, executes strategies (historical backtests and live demo trading), holds strategy configs, renders HTML reports, exposes an API and MCP.
- **1.3** **`agents`**: the assistant, on OpenClaw unless A0.2 picks another runtime. Uses `backtester` only through its API/MCP.
- **1.4** `backtester` is built first and works fully on its own, before `agents` exists.
- **1.5** More projects may be added later (e.g. website/billing).

### Layout

```
v2/
├── docs/
│   ├── business/        business spec
│   └── dev/             dev plan, dev specs
├── backtester/          project 1
└── agents/              project 2
```

## 2. Common rules

- **2.1** Python 3.12, `uv` for dependencies, `ruff` for lint/format, `pytest` for tests.
- **2.2** Configs validated with `pydantic`.
- **2.3** Each project runs in Docker Compose.
- **2.4** Secrets (MT5 logins, API keys) live in per-target `.env` files, never in git.
- **2.5** Every stage ends deployed and running on the server, not only locally.

## 2a. MT5 constraint

- **2a.1** Only **one MT5 instance** runs on the server. Running several MT5 instances on one server is not possible.
- **2a.2** That instance is logged in to **one demo account**, used for live strategy testing.
- **2a.3** The same instance is the source of historical data for backtests.
- **2a.4** So there are no per-user or per-account MT5 terminals.

## 3. Deploy and run (from day 1)

- **3.1** One command deploys to any target: `./deploy.sh <target>`.
- **3.2** Targets are files: `deploy/targets/local.env`, `deploy/targets/server.env` (host, SSH user, paths, ports).
- **3.3** `local` installs on this machine; any other target installs over SSH on a remote server.
- **3.4** Deploy steps: build → copy/start containers → run health check → print status.
- **3.5** Remote deploy uses Docker contexts over SSH, so no container registry is needed at first.
- **3.6** Persistent volumes: MT5 terminal data, historical data cache, run results, reports.
- **3.7** Companion commands: `./status.sh <target>`, `./logs.sh <target>`, `./stop.sh <target>`.
- **3.8** Server bootstrap script for a fresh machine (Docker, firewall, user).

---

## 4. Project 1: `backtester`

### Stage B0: Spikes and preparation

- **B0.1** Run the MT5 terminal headless on a Linux server, under Wine in Docker. Fallback if that fails: a Windows VM.
- **B0.2** Start the terminal and log in to a demo account automatically from a script, with no manual clicks.
- **B0.3** Connect Python to MT5. The official `MetaTrader5` package is Windows-only, so under Wine it needs a bridge (Windows Python inside Wine plus RPC to the Linux side). Pick the approach.
- **B0.4** Prove the basics from Python: read bars and ticks, read account info, open and close an order on demo.
- **B0.5** Check history depth: how many years of M1/M5/H1 data the demo server gives per instrument.
- **B0.6** Minimal MCP server with 2 tools (`get_price`, `account_info`), callable from Claude/OpenClaw.
- **B0.7** Project skeleton and deploy: repo layout, Dockerfile, compose, `deploy.sh` working for `local` and `server`, health endpoint.
- **B0.8** **[P]** Onion layout in `backtester/src/backtester/` (`domain`, `app`, `adapters`, `entrypoints`) with an import-linter `layers` contract run alongside ruff; a violation fails lint.

**Done when:** a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command.

### Stage B1: Core backtest engine

- **B1.1** Market data loader: download bars from MT5, cache them locally (Parquet), reuse the cache. The cache keeps load off the single MT5 instance.
- **B1.2** Strategy interface: one Python class per strategy **type**, with methods for setup, a new-bar hook and a signal → order step.
- **B1.3** Strategy configs: `strategies/<type>/<name>.json`, holding type, instruments, timeframe, period, parameters, risk, sessions.
- **B1.4** Config schema per type; invalid configs fail with a clear error.
- **B1.5** Backtest runner: bar-by-bar simulation, with orders, stop loss/take profit, spread and commission.
- **B1.6** Results: trade list plus metrics (trades, win rate, average R, profit factor, expectancy, max drawdown, equity curve).
- **B1.7** Results saved per run under `runs/<run_id>/` (config snapshot, trades, metrics).
- **B1.8** CLI: `bt run strategies/<type>/<name>.json --from 2022-01-01 --to 2025-12-31`.
- **B1.9** 1–2 real strategy types from the founder, as reference implementations.
- **B1.10** Tests: a golden-result test per strategy type on fixed data.

**Done when:** the founder's first strategy runs from a JSON config on the server and gives reproducible metrics.

### Stage B2: HTML reports

- **B2.1** One self-contained HTML page per run, with all its data embedded.
- **B2.2** Content: price chart with entries and exits, equity curve, drawdown, metrics table, trade list.
- **B2.3** Built-in web server serves reports at `/r/<random_id>`, with long unguessable IDs.
- **B2.4** CLI prints the report URL after a run.

**Done when:** every run produces a link that opens in a browser from anywhere.

### Stage B3: Live demo mode

- **B3.1** The same strategy class and config run live on the single demo account (`--mode live`).
- **B3.2** Hard safety check: live mode refuses to start on a non-demo account.
- **B3.3** Several strategies can run at once on the demo account; each strategy's orders carry its own ID.
- **B3.4** Start and stop of live runs: **admin only**.
- **B3.5** Runs survive restarts.
- **B3.6** Live run log: signals, orders, fills, P&L.
- **B3.7** Live run view: **open to everyone with the link**. Same format as backtest reports, refreshed periodically.

**Done when:** a strategy trades on demo for a week unattended and its report matches its log.

### Stage B4: API and MCP

- **B4.1** REST API (FastAPI): list strategy types and configs; start a backtest as an async job; job status; results; report link; status and view links of live runs.
- **B4.2** Admin-only endpoints: start and stop live runs.
- **B4.3** Run with overridden parameters (base config plus changes) without editing files.
- **B4.4** API keys with two roles: `user` and `admin`.
- **B4.5** MCP server as a thin layer over the same API. Admin tools are not exposed to the agents' MCP access.
- **B4.6** Job queue with limits on parallel runs.

**Done when:** Claude/OpenClaw can run a backtest through MCP and return the report link.

### Stage B5: Later (brief)

- **B5.1** Signal-only mode: strategy runs live, emits signals, does not trade. This becomes the source for pattern alerts in `agents`.
- **B5.2** Parameter sweeps and optimisation.
- **B5.3** Walk-forward and out-of-sample checks.
- **B5.4** Tick-level backtests.
- **B5.5** Monitoring and alerting for the service.

---

## 5. Project 2: `agents`

### Stage A0: Spikes and preparation

- **A0.1** OpenClaw: install, run, connect a custom tool or MCP server.
- **A0.2** Trader isolation. Decision gate: choose the agent runtime before A0.6.
  - **A0.2.1** Known from OpenClaw docs (2026-11-25):
    - default `session.dmScope: main` puts all DM senders in one conversation; `per-channel-peer` separates conversations only;
    - memory, workspace, skills and auth are per agent, so traders sharing one agent share them;
    - full separation needs one agent per trader (`agents add --bind`); automatic per-user agents are documented only for Feishu;
    - an agent workspace is not a sandbox unless sandboxing is on; cross-agent session access is on by default (`tools.agentToAgent`, `tools.sessions.visibility`);
    - the docs state that one shared agent is not a security boundary.
  - **A0.2.2** Spike: one agent per trader, sandboxing on, cross-agent access off, agent created automatically at onboarding. Two test traders each try to read the other's history, memory and files through chat. `openclaw security audit` passes.
  - **A0.2.3** Spike: our MCP/plugin tools receive the sender identity from the channel, not from the model.
  - **A0.2.4** **[P]** Trader data (accounts, rules, trades, profile) lives in the `agents` store and is reached only through our tools, keyed by the trusted sender identity from A0.2.3. Runtime memory holds nothing that must stay private.
  - **A0.2.5** Options:
    - **a** OpenClaw, one agent per trader, one gateway;
    - **b** OpenClaw, one gateway container per trader (host boundary; ops cost grows per trader);
    - **c** own Python bot: chat-app SDK + Claude API tool runner, isolation in our code; OpenClaw dropped.
  - **A0.2.6** **[P]** Pick **a** if A0.2.2 and A0.2.3 pass; **b** if only A0.2.3 passes; otherwise **c**. Record the decision in `docs/dev/A0-agent-runtime.md` and update `CLAUDE.md` and 1.3 if OpenClaw is dropped.
- **A0.3** Chat app: which app traders use; check that the assistant can write first, and that the app supports the A0.2 isolation setup.
- **A0.4** Read-only monitoring of traders' accounts via investor password. It can't use our server's MT5 (one instance only, see 2a), so it needs another approach, e.g. a third-party MT5 cloud API.
- **A0.5** Economic calendar data source.
- **A0.6** Project skeleton and deploy, using the same `deploy.sh <target>` approach.
- **A0.7** **[P]** Agent skills, after the A0.2 decision:
  - **A0.7.1** Project skill for the chosen runtime: docs entry point (`https://docs.openclaw.ai/llms.txt` for OpenClaw), tool vs plugin vs MCP choice, isolation config, chat app, proactive messages.
  - **A0.7.2** Reuse installed skills: `mcp-builder` for the `backtester` tools the assistant calls; `skill-creator` for the assistant's own skills (OpenClaw uses the same `SKILL.md` format); `claude-api` if the model is Claude. No third-party agent skills.

**Done when:** the runtime is chosen with A0.2.2–A0.2.3 results recorded, and a test trader cannot see another trader's data through chat.

### Stage A1: Assistant + backtests

- **A1.1** Assistant runs on the A0.2 runtime and is reachable in chat.
- **A1.2** Connected to `backtester` via MCP: list strategies, run backtests, return report links.
- **A1.3** First rollout: founder only.
- **A1.4** **[P]** Behaviour evals on fixed conversations: every stat comes from a backtest result, tone matches the trader's setting, no other trader's data appears. Run before each deploy.

### Stage A2: Account monitoring and discipline

- **A2.1** Connect MT5 accounts via investor password.
- **A2.2** Trade reviews and discipline flags.
- **A2.3** Challenge guard.

### Stage A3: Market context

- **A3.1** Morning brief.
- **A3.2** Expirations, period ends, holidays, news warnings.

### Stage A4: Later (brief)

- **A4.1** Pattern alerts from `backtester` signal-only mode.
- **A4.2** Onboarding and trader profiles.
- **A4.3** Memory and notification controls.
- **A4.4** Opening to more traders, then commercial features.

---

## 6. Order of work

```
B0 ─► B1 ─► B2 ─► B3 ─► B4 ─► B5 ...
                         │
                A0 ──────┴─► A1 ─► A2 ─► A3 ─► A4 ...
```

- **6.1** A0 spikes can run in parallel with B2–B3.
- **6.2** A1 starts once B4 (API + MCP) is ready.
