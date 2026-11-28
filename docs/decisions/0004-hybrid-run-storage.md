# 0004: Hybrid run storage: SQLite index plus write-once run folders

- Status: accepted
- Date: 2026-11-25 (backfilled 2026-11-28 from `38bd045`)
- Related: BTS-1.9, BTS-1.10, B1.27, B1.28, B1.30

## Context

- Every run is saved, can be reopened, and can be found by strategy, instrument, period or requester (BTS-1.9).
- A run is a fixed record that can be repeated with the same result (BTS-1.10, B1.27).

## Options

Not recorded.

## Decision

- SQLite holds one row per run and is the only way to list and filter runs. It also holds jobs, live-run state, report IDs and API keys.
- Run files live under `runs/<run_id>/`, are written once and are never changed (B1.28).

## Consequences

- Find runs through the database, never by scanning folders.
- Schema migrations are versioned in the repo and run on start (B1.28.3).
- The SQLite file needs a daily backup (B1.30).
