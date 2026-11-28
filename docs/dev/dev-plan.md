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
- **3.6** Persistent volumes: MT5 terminal data, historical data cache, SQLite database, run results, reports.
- **3.7** Companion commands: `./status.sh <target>`, `./logs.sh <target>`, `./stop.sh <target>`.
- **3.8** Server bootstrap script for a fresh machine (Docker, firewall, user).

---

## 4. Project 1: `backtester`

Business requirements and the full stage lists are in [backtester-plan.md](backtester-plan.md).

- **B0** Spikes and preparation: MT5 under Wine, Python bridge, project skeleton and deploy.
- **B1** Core backtest engine: data cache, reference data (instrument specs history, calendar), strategy types and configs, runner, metrics, versioned runs, strategy tiers, `bt` CLI.
- **B2** HTML reports served at public, unguessable links.
- **B3** Live modes on the single demo account: demo trading and signal-only; admin-only start/stop.
- **B4** REST API and MCP, with `user` and `admin` roles, run reuse, per-key limits and webhooks.
- **B5** Later: sweeps, walk-forward, tick-level, monitoring, extended analysis; prop-challenge check skipped for now.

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
- **A0.5** Economic calendar data source. `backtester` owns the calendar dataset and serves it through its API (backtester-plan B1.12, B4.14).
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
