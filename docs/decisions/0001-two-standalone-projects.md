# 0001: Two standalone projects, joined only by API and MCP

- Status: accepted
- Date: 2026-11-16 (backfilled 2026-11-28 from `d82b5c5`)
- Related: DEV-1.1–1.4, B4.15

## Context

- The founder needs to validate strategies before the assistant exists (DEV-1.4, BTS-1.25).
- The assistant needs backtests, reports and calendar data, but not MT5 or the engine itself.

## Options

Not recorded.

## Decision

- Build two standalone Python projects, `backtester` and `agents`. `agents` reaches `backtester` only through its REST API and MCP, and never imports its code.

## Consequences

- Each project has its own dependencies, tests, Dockerfile, compose file and deploy (DEV-1.1).
- `backtester` is built and deployed first (DEV §6).
- The contract between them is the versioned OpenAPI schema, with contract tests in both projects (B4.15).
