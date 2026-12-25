# Roadmap

Stages and their status for both projects. ID prefix: **DEV** (cite as `DEV-6.1`). Stage items (`B1.5`, `A0.2`) are cited by their own IDs. Docs layout and conventions are in [README.md](README.md); the structure is in [architecture.md](architecture.md).

## 1–3. *Moved to [architecture.md](architecture.md) on 2026-12-03: DEV-1 → ARCH-1, DEV-2 → ARCH-2, DEV-2a → ARCH-3, DEV-3 → ARCH-6, same item numbers.*

---

## 4. Project 1: `backtester`

Requirements are in [product-backtester.md](product-backtester.md) (BTS). The full stage lists are in [roadmap-backtester.md](roadmap-backtester.md).

- **B0** Spikes and preparation: MT5 under Wine, Python bridge, project skeleton and deploy.
- **B1** Core backtest engine: data cache, reference data (instrument specs history, calendar), strategy types and configs, runner, metrics, versioned runs, strategy tiers, `bt` CLI.
- **B2** Web UI: run viewer (chart with strategy elements, tables, stats) and data view, at run links with no login.
- **B3** Live modes on the single demo account: demo trading and signal-only, started and stopped from the UI, with a live view that updates on its own.
- **B4** REST API and MCP, backtest launcher in the UI, saved configs, run reuse, job limits and webhooks.
- **B6** Refinements to finished stages, found in use.
- **B5** Later: sweeps, walk-forward, tick-level, monitoring, extended analysis; prop-challenge check skipped for now.

---

## 5. Project 2: `assistant`

Requirements are in [product.md](product.md) (BIZ). The full stage lists are in [roadmap-assistant.md](roadmap-assistant.md).

- **A0** Spikes and preparation: skeleton and deploy; our own agent runtime on the Claude API with login, web chat app and usage ledger (OpenClaw dropped 2026-12-24); account monitoring source, calendar source, agent skills.
- **A1** Assistant reachable in chat, running backtests through `backtester` MCP; founder-only first rollout; behaviour evals.
- **A2** Account monitoring via investor password, trade reviews, discipline flags, challenge guard.
- **A3** Market context: morning brief, expirations, period ends, holidays, news warnings.
- **A4** Later: pattern alerts, onboarding and profiles, memory and notification controls, opening to more traders.

---

## 6. Order of work

```
B0 ─► B1 ─► B2 ─► B4 ─► B3 ─► B6 ─► B5 ...
                   │
          A0 ──────┴─► A1 ─► A2 ─► A3 ─► A4 ...
```

- **6.1** A0 spikes can run in parallel with B1–B2.
- **6.2** A1 starts once B4 (API + MCP) is ready.

## 7. Stage status

- **7.1** Update a stage's row when its status changes. A stage is `done` only when it's deployed and running on the server (ARCH-2.5).

| Stage | Status | Specs |
|---|---|---|
| B0 | done | [B0-onion-layout](specs/backtester/B0-onion-layout/spec.md) (B0.8), [B0-mt5-terminal](specs/backtester/B0-mt5-terminal/spec.md) (B0.1, B0.2), [B0-mt5-bridge](specs/backtester/B0-mt5-bridge/spec.md) (B0.3, B0.4, B0.9), [B0-data-sources](specs/backtester/B0-data-sources/spec.md) (B0.5, B0.10), [B0-deploy-skeleton](specs/backtester/B0-deploy-skeleton/spec.md) (B0.7, B0.6) |
| B1 | done | [B1-walking-skeleton](specs/backtester/B1-walking-skeleton/spec.md) (B1.25), [B1-minimal-chart](specs/backtester/B1-minimal-chart/spec.md) (B2.7, B2.11), [B1-reference-data](specs/backtester/B1-reference-data/spec.md) (B1.7–B1.11), [B1-market-data](specs/backtester/B1-market-data/spec.md) (B1.1–B1.6, B1.31), [B1-strategy-sdk](specs/backtester/B1-strategy-sdk/spec.md) (B1.13, B1.15–B1.18, B1.34, B1.35), [B1-execution](specs/backtester/B1-execution/spec.md) (B1.20, B1.24, B1.33, B1.36), [B1-costs-margin](specs/backtester/B1-costs-margin/spec.md) (B1.21, B1.22), [B1-run-store](specs/backtester/B1-run-store/spec.md) (B1.26, B1.27, B1.29, B1.30), [B1-mz-e50-core](specs/backtester/B1-mz-e50-core/spec.md) (B1.37; starts B1.32), [B1-run-memory-warning](specs/backtester/B1-run-memory-warning/spec.md) (B1.38), [B1-mz-e50-chain](specs/backtester/B1-mz-e50-chain/spec.md) (B1.32), [B1-shared-parts](specs/backtester/B1-shared-parts/spec.md) (B1.14, B1.19), [B1-atr-zone-e50](specs/backtester/B1-atr-zone-e50/spec.md) (B1.32), [B1-independent-positions](specs/backtester/B1-independent-positions/spec.md) (B1.39), [B1-atr-zone-e50-variant-d](specs/backtester/B1-atr-zone-e50-variant-d/spec.md) (B1.32) |
| B2 | in progress | [B2-run-viewer](specs/backtester/B2-run-viewer/spec.md) (B2.1, B2.2, B2.4, B2.6, B2.12), [B2-run-panels](specs/backtester/B2-run-panels/spec.md) (B2.5, B2.8, B2.10, B2.13, B2.14), [B2-data-view](specs/backtester/B2-data-view/spec.md) (B2.9) |
| B3 | done | [B3-live-runner](specs/backtester/B3-live-runner/spec.md) (B3.1, B3.2, B3.3, B3.5), [B3-live-events](specs/backtester/B3-live-events/spec.md) (B3.6, B3.7, B3.8), [B3-live-view](specs/backtester/B3-live-view/spec.md) (B3.9), [B3-live-launcher](specs/backtester/B3-live-launcher/spec.md) (B3.4, B3.11), [B3-drift-check](specs/backtester/B3-drift-check/spec.md) (B3.10) |
| B4 | done | [B4-jobs](specs/backtester/B4-jobs/spec.md) (B4.6, B4.8, B4.9, B4.10, B4.12), [B4-api](specs/backtester/B4-api/spec.md) (B4.1, B4.3, B4.7, B4.11, B4.13, B4.15, B4.18, B4.19), [B4-mcp](specs/backtester/B4-mcp/spec.md) (B4.5, B4.14), [B4-launcher](specs/backtester/B4-launcher/spec.md) (B4.16, B4.17) |
| B6 | done | [B6-crowded-markers](specs/backtester/B6-crowded-markers/spec.md) (B6.1), [B6-chart-jumps](specs/backtester/B6-chart-jumps/spec.md) (B6.2), [B6-table-navigation](specs/backtester/B6-table-navigation/spec.md) (B6.3, B6.4, B6.5), [B6-one-paint](specs/backtester/B6-one-paint/spec.md) (B6.6, B6.7), [B6-open-access](specs/backtester/B6-open-access/spec.md) (B6.8, B6.9) |
| B5 | in progress | [B5-trade-breakdown](specs/backtester/B5-trade-breakdown/spec.md) (B5.11) |
| A0 | in progress | [A0-skeleton](specs/assistant/A0-skeleton/spec.md) (A0.6, A0.7), [A0-runtime](specs/assistant/A0-runtime/spec.md) (A0.1, A0.2, A0.3), [A0-account-source](specs/assistant/A0-account-source/spec.md) (A0.4) |
| A1 | not started | — |
| A2 | not started | — |
| A3 | not started | — |
| A4 | later | — |
