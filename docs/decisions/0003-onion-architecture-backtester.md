# 0003: Onion Architecture for `backtester`

- Status: accepted
- Date: 2026-11-25 (backfilled 2026-11-28 from `3502c52`)
- Related: B0.8, B1.13, skill `onion-architecture`

## Context

- `backtester` talks to many outside systems: the MT5 bridge, the Parquet cache, SQLite, run files, HTML reports, FastAPI and MCP.
- The same strategy class runs in backtest, live and signal modes (B1.13), and core logic must be testable without MT5 or Wine.

## Options

- **a** Generic API → service → repository layering.
- **b** Onion Architecture: dependencies point inward to a pure core.

## Decision

- **b**: layers `domain`, `app`, `adapters`, `entrypoints` under `backtester/src/backtester/`, with dependencies pointing inward. Add a port only where two real implementations exist. The rules are in the `onion-architecture` skill.

## Consequences

- An import-linter `layers` contract runs with lint, and a violation fails it (B0.8). A failing contract means the code moves, not the contract.
- Wiring happens only in `entrypoints`. Safety rules live in the core, so no wiring can skip them.
