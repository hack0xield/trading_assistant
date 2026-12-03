# Roadmap

Stages and their status for both projects. ID prefix: **DEV** (cite as `DEV-6.1`). Stage items (`B1.5`, `A0.2`) are cited by their own IDs. Conventions are in [README.md](README.md); the structure is in [architecture.md](architecture.md).

## 1–3. *Moved to [architecture.md](architecture.md) on 2026-12-03: DEV-1 → ARCH-1, DEV-2 → ARCH-2, DEV-2a → ARCH-3, DEV-3 → ARCH-6, same item numbers.*

---

## 4. Project 1: `backtester`

Requirements are in [product-backtester.md](product-backtester.md) (BTS). The full stage lists are in [roadmap-backtester.md](roadmap-backtester.md).

- **B0** Spikes and preparation: MT5 under Wine, Python bridge, project skeleton and deploy.
- **B1** Core backtest engine: data cache, reference data (instrument specs history, calendar), strategy types and configs, runner, metrics, versioned runs, strategy tiers, `bt` CLI.
- **B2** HTML reports served at public, unguessable links.
- **B3** Live modes on the single demo account: demo trading and signal-only; admin-only start/stop.
- **B4** REST API and MCP, with `user` and `admin` roles, run reuse, per-key limits and webhooks.
- **B5** Later: sweeps, walk-forward, tick-level, monitoring, extended analysis; prop-challenge check skipped for now.

---

## 5. Project 2: `agents`

Requirements are in [product.md](product.md) (BIZ). The full stage lists are in [roadmap-agents.md](roadmap-agents.md).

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

- **7.1** Update a stage's row when its status changes. A stage is `done` only when it's deployed and running on the server (ARCH-2.5).

| Stage | Status | Specs |
|---|---|---|
| B0 | in progress | [B0-onion-layout](specs/B0-onion-layout/spec.md) (B0.8) |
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
