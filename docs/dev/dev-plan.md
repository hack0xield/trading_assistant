# Development Plan

Roadmap for both projects. ID prefix: **DEV** (cite as `DEV-2.5`). Stage items (`B1.5`, `A0.2`) are cited by their own IDs. Conventions are in [docs/README.md](../README.md).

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
│   ├── README.md        doc conventions: IDs, statuses, decisions
│   ├── business/        business specs, glossary
│   ├── dev/             dev plan, project plans, dev specs, architecture overview
│   ├── guides/          how-to guides for traders and admins
│   └── decisions/       ADRs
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
- **3.6** Persistent volumes: MT5 terminal data, historical data cache, SQLite database, run results, reports.
- **3.7** Companion commands: `./status.sh <target>`, `./logs.sh <target>`, `./stop.sh <target>`.
- **3.8** Server bootstrap script for a fresh machine (Docker, firewall, user).

---

## 4. Project 1: `backtester`

Requirements are in [backtester-spec.md](../business/backtester-spec.md) (BTS). The full stage lists are in [backtester-plan.md](backtester-plan.md).

- **B0** Spikes and preparation: MT5 under Wine, Python bridge, project skeleton and deploy.
- **B1** Core backtest engine: data cache, reference data (instrument specs history, calendar), strategy types and configs, runner, metrics, versioned runs, strategy tiers, `bt` CLI.
- **B2** HTML reports served at public, unguessable links.
- **B3** Live modes on the single demo account: demo trading and signal-only; admin-only start/stop.
- **B4** REST API and MCP, with `user` and `admin` roles, run reuse, per-key limits and webhooks.
- **B5** Later: sweeps, walk-forward, tick-level, monitoring, extended analysis; prop-challenge check skipped for now.

---

## 5. Project 2: `agents`

Requirements are in [business-spec.md](../business/business-spec.md) (BIZ). The full stage lists are in [agents-plan.md](agents-plan.md).

- **A0** Spikes and preparation: OpenClaw, trader-isolation decision gate (picks the agent runtime), chat app, account monitoring source, calendar source, skeleton and deploy, agent skills.
- **A1** Assistant reachable in chat, running backtests through `backtester` MCP; founder-only first rollout; behaviour evals.
- **A2** Account monitoring via investor password, trade reviews, discipline flags, challenge guard.
- **A3** Market context: morning brief, expirations, period ends, holidays, news warnings.
- **A4** Later: pattern alerts, onboarding and profiles, memory and notification controls, opening to more traders.

---

## 6. Order of work

```
B0 ─► B1 ─► B2 ─► B3 ─► B4 ─► B5 ...
                         │
                A0 ──────┴─► A1 ─► A2 ─► A3 ─► A4 ...
```

- **6.1** A0 spikes can run in parallel with B2–B3.
- **6.2** A1 starts once B4 (API + MCP) is ready.

## 7. Stage status

- **7.1** Update a stage's row when its status changes. A stage is `done` only when it's deployed and running on the server (2.5).

| Stage | Status | Dev specs |
|---|---|---|
| B0 | in progress | [B0-onion-layout](B0-onion-layout.md) (B0.8) |
| B1 | not started | — |
| B2 | not started | — |
| B3 | not started | — |
| B4 | not started | — |
| B5 | later | — |
| A0 | not started | — |
| A1 | not started | — |
| A2 | not started | — |
| A3 | not started | — |
| A4 | later | — |
