# B1: Run memory warning per deploy target

- Status: done
- Stage: `B1.38` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: —
- Changed later: B4-jobs (2026-12-12, after this spec was done): AC-8, AC-9, D-3
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 1.4, D-3

## 1. Problem and motivation

- 1.1 A `bt run` keeps every bar of its period in memory, and its peak grows with the number of M1 bars. Measured: `sample_ma_cross/eurusd_m1.json` 2021–2025 on `server` (1,861,227 M1 bars) peaked at 2.6 GiB RSS on a 3.3 GiB, 2-CPU host, next to `mt5` (about 400 MiB idle, 750 MiB while it syncs) (`backtester/INSIGHTS.md` 2026-12-09).
- 1.2 A 6-year M1 run (about 2.2 M bars, e.g. the `margin_zone_e50` runs of `B1-mz-e50-core`) is estimated at about 3 GiB and may run out of memory on the server. Today nothing says so before the run loads its bars.
- 1.3 The cost per M1 bar depends on the config's lowest timeframe: with M1, the run keeps a `Bar` per M1 bar plus its chart values and steps (about 1.4 KB per bar from 1.1); from H1 up, M1 bars stay only as array columns (`M1Columns`, about 50 bytes per bar).
- 1.4 The user is the admin (the founder), who starts runs on `local` (31 GiB) and `server` (3.3 GiB) with one default `period` per config, shared by both targets. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): `server` has 8192 MB (`B0-deploy-skeleton` 1.4).*

## 2. Goals

- 2.1 Each deploy target states the memory one run may use on its host; `local` allows more than `server`.
- 2.2 `bt run` and `bt rerun` warn, before any bridge request, when a run's estimated peak memory is above the target's value, and then go on.
- 2.3 The estimate comes from measured runs, recorded once, not from a guess.
- 2.4 A run killed for lack of memory says so instead of ending silently with 137.

## 3. Non-goals

- 3.1 Refusing a run, and job limits (parallel jobs, max run size, timeout) — B4.9 in `B4-jobs`, which may reuse this estimate and setting (D-1).
- 3.2 Memory of other runs at the same time, or of `mt5` while it syncs — the estimate covers one run; B4.9's parallel-job limit covers the rest.
- 3.3 A Docker memory cap on the `app` service — a warning, not a refusal, was decided (founder, 2026-12-10).
- 3.4 Lowering a run's memory (streaming bars, fewer objects per bar) — a separate engine change; the constants of AC-6 are then measured again.
- 3.5 A limit per strategy config — the limit belongs to the target, configs keep one default `period` (founder, 2026-12-10).
- 3.6 Storing the warning with the run — it describes the host, not the result (D-4).

## 4. User stories

- 4.1 As the admin, I start a 6-year M1 run on the server and see, before any bars load, that it may run out of memory, so I can stop it with Ctrl-C or shorten the period.

## 5. Acceptance criteria

### Setting

- **AC-1** The `app` service shall pass the target file's `RUN_MEMORY_MIB` value to `bt` as the environment variable `RUN_MEMORY_MIB`, empty when the target file has no such line. (covers `B1.38`)
- **AC-2** IF a target file has no `RUN_MEMORY_MIB` line, THEN `./deploy.sh <target>` and `./bt.sh <target>` shall behave as they do with the line present. (covers `B1.38`)
- **AC-3** The files `deploy/targets/local.env.example` and `deploy/targets/server.env.example` shall each hold one `RUN_MEMORY_MIB=<n>` line, with a comment saying how `<n>` was derived (D-3), the `local` value larger than the `server` value. (covers `B1.38`)
- **AC-4** IF `RUN_MEMORY_MIB` is set and does not match `[1-9][0-9]*`, THEN `bt run` and `bt rerun` shall exit 1 with `bad RUN_MEMORY_MIB: <value>` (control characters escaped) before any bridge request. (covers `B1.38`)
- **AC-5** IF `RUN_MEMORY_MIB` is unset or empty, THEN `bt run` and `bt rerun` shall print `RUN_MEMORY_MIB not set; no memory check` to stderr before any bridge request and run with no estimate. (covers `B1.38`)

### Estimate

- **AC-6** The run memory estimate shall be `base + per_bar × n` MiB rounded up to a whole MiB, where `n` is the M1 bar count of AC-7, `base` is one engine constant and `per_bar` is one engine constant for configs whose lowest timeframe is M1 and another for all other configs, each set from AC-14 (D-2). (covers `B1.38`)
- **AC-7** The run memory estimate shall count M1 bars from the `trading_calendar` version the run reads, over each broker day of the period it runs (after an accepted short history, `B1-market-data` AC-23): 0 for a day that starts after the run's `now`; otherwise 1440 minus the minutes from `break_start` to `break_end` for an `open` day, 0 for a `closed` day, and 1440 for an `unknown` day, a day with no row, or a day after the version's last day. (covers `B1.38`)

### Warning

- **AC-8** WHERE `RUN_MEMORY_MIB` is set, WHEN a run's estimate is above it, `bt run` shall print to stderr `warning: this run may need about <est> MiB for <n> M1 bars; RUN_MEMORY_MIB on this target is <limit> MiB, so it may run out of memory` and go on with the run. (covers `B1.38`) *Changed after this spec was done, by B4-jobs AC-17, AC-21 (D-3), 2026-12-12: after the warning, `bt run` waits until no other run holds memory, then runs.*
- **AC-9** WHERE `RUN_MEMORY_MIB` is set, WHEN a run's estimate is at or below it, `bt run` shall print nothing for the memory check. (covers `B1.38`) *Changed after this spec was done, by B4-jobs AC-17 (D-3), 2026-12-12: when the estimates held by other runs plus this one are above `RUN_MEMORY_MIB`, `bt run` prints `waiting for memory: …` and waits.*
- **AC-10** WHEN `bt run` prints the AC-8 warning, it shall print it after the short-history check and the dataset coverage notes, and before it sends the run's first bridge request. (covers `B1.38`)
- **AC-11** WHEN `bt rerun` runs, it shall apply AC-6–AC-10 to the period and config it reruns. (covers `B1.38`)
- **AC-12** The run's stored files and its exit code shall be the same whether or not the AC-8 warning was printed. (covers `B1.38`)
- **AC-13** WHEN `bt` in the `app` service exits with code 137, `./bt.sh` shall print `bt was killed (exit 137): out of memory?` to stderr and exit 137. (covers `B1.38`)

### Measurement

- **AC-14** WHEN the constants of AC-6 are set, `backtester/INSIGHTS.md` shall hold one entry with the peak RSS of `bt run` on `local`, M1 cache warm, for `strategies/sample_ma_cross/eurusd_m1.json` and `strategies/sample_ma_cross/eurusd_h1.json`, each over 1, 2 and 4 years, and the `base` and both `per_bar` values fitted from them (D-2). (covers `B1.38`)
- **AC-15** WHEN `strategies/sample_ma_cross/eurusd_m1.json` runs 2021-01-01–2025-12-31 on `server` with the M1 cache warm, its peak RSS shall be at most its AC-6 estimate and at least 85 % of it, and the AC-14 entry shall hold both numbers (D-5). (covers `B1.38`, `ARCH-2.5`)

### Deploy

- **AC-16** WHEN the founder has added the AC-3 line to `deploy/targets/server.env` and `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_m1.json --from 2020-01-01 --to 2025-12-31` shall print the AC-8 warning; the check stops it with SIGTERM once the warning shows. (covers `B1.38`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A period that has not started, or only closed days → estimate `base` (AC-7), no warning unless `RUN_MEMORY_MIB` is below `base`.
- 6.2 A period past the calendar's last day, or the current month → its days that have started count 1440, the rest 0 (AC-7), so the estimate is an upper bound.
- 6.3 A short history refused (`B1-market-data` AC-22) → `bt run` exits before the check; no estimate is printed.
- 6.4 A run with the warning that finishes → stored and indexed like any run (AC-12).
- 6.5 A run with the warning killed by the kernel → `bt` writes no run folder, since a run is written once it finishes (`backtester/main-spec` 4.3.3); `./bt.sh` prints AC-13.
- 6.6 `RUN_MEMORY_MIB` exported in the caller's shell → compose takes it over the target file (`backtester/INSIGHTS.md` 2026-12-10); not guarded, as for the other keys.
- 6.7 A strategy type with many chart elements on M1 → may exceed the estimate; AC-15's bounds hold for `sample_ma_cross` only. The constants are measured again when a type's run on the server peaks above its estimate **[P]** (D-5).
- 6.8 A symbol whose calendar rows are all `unknown` → the short-history check lets the run through (`B1-market-data` AC-21), and its days before the version's first row count 1440 (AC-7).

## 7. Non-functional requirements

- 7.1 Performance: the check reads only the calendar rows the run already reads; it adds no bridge request and under 1 s to a 6-year run **[P]**.
- 7.2 Observability: the warning and the notice go to stderr with the other run warnings; stdout keeps the metrics and the link.

## 8. Inputs (provenance)

- 8.1 `RUN_MEMORY_MIB` from the target file — [reused: `B0-deploy-skeleton` target files, compose interpolation]
- 8.2 Trading calendar rows of the run's period — [reused: `B1-market-data` AC-19, AC-21, the `trading_calendar` dataset]
- 8.3 Run period and lowest timeframe — [reused: `B1-strategy-sdk` config, `B1-walking-skeleton` `bt run`, `B1-run-store` `bt rerun`]
- 8.4 `base` and `per_bar` constants — [deterministic: peak RSS of the measured runs of AC-14, AC-15]

## 9. Untrusted inputs

- 9.1 `RUN_MEMORY_MIB` — written by the admin; checked against `[1-9][0-9]*` (AC-4), shown escaped when refused; data, never run.

## 10. Decisions

- **D-1** The limit is a memory budget per deploy target, `RUN_MEMORY_MIB` in `deploy/targets/<target>.env`, and the cost per M1 bar is an engine constant in code (founder, 2026-12-10). Why: host size belongs to the target and cost per bar to the engine; an engine change then needs no edit of the target files, and B4.9 can reuse both. Rejected: `RUN_MAX_M1_BARS` in the target file — mixes host and engine, and warns H1 configs about 25 times too early (1.3); a limit per config — configs share one `period` across targets.
- **D-2** The estimate is linear in the M1 bar count, with one `base` and two `per_bar` values: lowest timeframe M1, and any other (founder, 2026-12-10). Bars are counted from `trading_calendar`, an upper bound with no bridge request. Why: memory per M1 bar differs by a factor of about 25 between the two (1.3), and the calendar is read before the first bridge request already. Rejected: one `per_bar` — wrong for H1 configs; counting calendar days only — ignores breaks and closed days, off by about 30 % for FX.
- **D-3** `RUN_MEMORY_MIB` on `server` is the host's total memory minus 1 GiB for `mt5` (750 MiB while it syncs), `api`, `refdata` and the OS, about 2300 MiB on the 3.3 GiB host, checked against AC-15; on `local` 8192 MiB of 31 GiB (founder, 2026-12-10). The founder adds the line to the real target files, which no session edits. Why: the budget is what the host has left for one run. Rejected: deriving it at run time from `/proc/meminfo` — the container sees the host, not what `mt5` will take while syncing. *Replaced in part by B4-jobs D-3, 2026-12-12: `RUN_MEMORY_MIB` is the memory all runs on the host may hold together.* *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the same rule gives 6700 MiB on the 8192 MB server (`B0-deploy-skeleton` 1.4), rounded down because the system sees a little less than 8192 MB.*
- **D-4** The warning is printed, never stored, and never changes the exit code (founder, 2026-12-10). Why: it describes the host, not the run's result; storing it would change records and golden results. Rejected: a field in `quality.json` — the same run on `local` and `server` would differ.

- **D-5** AC-15 is one-sided: the server peak must not exceed the estimate and must reach at least 85 % of it (founder, 2026-12-10). Why: the warning fails only when the estimate is too low; a too-high estimate warns early, on the safe side. The floor keeps the estimate from drifting so high that it warns about runs that fit. Measured at 763e33c, `eurusd_m1.json` 2021–2025, warm cache, 8,877 trades on both targets: `server` (2 CPUs) 2,719.0 MiB, `local` 3,025.4 MiB, estimate 3,067 MiB (89 % and 99 %). Rejected: within 10 % both ways — fails on the server's lower peak (−11.3 %), which is harmless; separate constants per target — the estimate is an engine constant (D-1), and `local`'s higher peak already bounds `server`.

## 11. Open questions

_None._
