# 0002: One shared MT5 terminal on the server

- Status: accepted
- Date: 2026-11-16 (backfilled 2026-11-28 from DEV-2a)
- Related: DEV-2a, B0.1, B0.3, B1.1, B3.2, B3.3, A0.4

## Context

- Only one MT5 instance can run on the server (DEV-2a.1).
- The official `MetaTrader5` Python package is Windows-only, and the server runs Linux.

## Options

- **a** One terminal per user or account: not possible on one server (DEV-2a.4).
- **b** One shared terminal on one demo account.

## Decision

- **b**: one MT5 terminal under Wine, logged in to one demo account. It runs live strategy tests and is the source of historical data (DEV-2a.2, DEV-2a.3). Linux code reaches it through a bridge (B0.3).

## Consequences

- History is read from the local Parquet cache, and only missing bars are fetched, to keep load off the terminal (B1.1).
- Traders' own accounts need a separate read-only source, such as a cloud MT5 API (A0.4).
- Live mode refuses to start on a non-demo account (B3.2). Strategies share the demo account, and each one's orders carry its own ID (B3.3).
- Linux-side code never imports `MetaTrader5` directly.
