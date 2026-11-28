# 0005: Multi-user with trader isolation from day one

- Status: accepted
- Date: 2026-11-16 (backfilled 2026-11-28 from the founder's decisions of that date)
- Related: BIZ-1.2, BIZ-10.5, BTS-1.14, BTS-1.22, A0.2, A1.3, B4.7

## Context

- The product serves many traders, and each one's accounts, rules and memory are private (BIZ-1.2).
- The first rollout is for the founder only (A1.3).

## Options

- **a** Build for the founder alone first, then add multi-user support.
- **b** Design for many isolated traders from the start, and limit only the rollout.

## Decision

- **b**: the founder-only rollout is a rollout step, not a design shortcut.

## Consequences

- Trader isolation is a gate on choosing the agent runtime (A0.2).
- `backtester` serves many agent sessions at once, and each request carries the trader ID that `agents` got from the channel (BTS-1.14, B4.7).
- Exception for now: all runs are visible to all traders (BTS-1.22). Per-trader privacy of runs may come later.
