# Plan: B1 Run memory warning per deploy target

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-run-memory-warning` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3–2.4

## 1. Constraints

- 1.1 Onion layers: the bar count, the estimate and the warning text are pure `domain` code; only `entrypoints/cli.py` reads `RUN_MEMORY_MIB`; `run_backtest` gets the limit as an argument, `memory_limit_mib: int | None = None`, where `None` means no check, so the golden harness and app tests run unchanged — skill `onion-architecture`, ARCH-4.1–4.3
- 1.2 Nothing about memory is stored: `record.json`, `quality.json`, `ENGINE_VERSION` and the golden results stay as they are — D-4, AC-12
- 1.3 A check that must come before any bridge request is asserted with `bridge_ops(bridge) == []`, and the AC-10 order by the warning's place in stderr before the first `fetched` line — `tests/test_bt_run.py:148`, `backtester/INSIGHTS.md` 2026-12-07
- 1.4 Expected values come from the spec or a hand calculation: `tests/test_run_memory.py` passes its own `MemoryModel`, never the measured one; the CLI tests count `n` by hand from the fixture's calendar rows — skill `onion-architecture` Testing
- 1.5 `prepare()` in `tests/test_bt_run.py` sets `RUN_MEMORY_MIB=1000000`, so the tests that import it (`test_bt_rerun.py`, `test_bt_runs.py`, `test_tiers.py`, `test_api_strategy_types.py`) keep their exact stderr (AC-9)
- 1.6 The `app` service alone gets `RUN_MEMORY_MIB`, as `${RUN_MEMORY_MIB:-}`, not `${…:?}`, because a target file may leave it out (AC-2); no `env_file:` — skill `deploy-ops` 4.4
- 1.7 The real target files `deploy/targets/local.env` and `server.env` are never edited; the founder adds the line — D-3, root `CLAUDE.md` Do not touch
- 1.8 AC-4 escapes each control character (Unicode category `Cc`) as `\xNN`, unlike `clean`, which drops them: `1\x002` must not print as a valid-looking `12` — planning, founder 2026-12-10
- 1.9 implement deploys only to `local`. AC-15 and AC-16 run on `server` by the founder after `./deploy.sh server`; step 2.4 runs the same commands on `local`. The spec stays `in progress` after the Finish report until the founder sends the server peak RSS of AC-15; implement then adds it to the AC-14 entry, sets `done` and deletes this plan — planning, founder 2026-12-10
- 1.10 Step 2.4 stops and asks the founder when the fit misses any measured run by more than 10 %, or the local 2021–2025 M1 run's peak RSS is more than 10 % from its estimate: the linear model of D-2 is then in doubt — D-2, AC-15
- 1.11 The constants are measured last, after the code (2.4), because a bad fit changes only `MODEL`'s values, not the code built before it

## 2. Steps

### 2.1 [x] Count M1 bars and estimate run memory
- Covers: AC-6, AC-7
- Files: `src/backtester/domain/runs/memory.py` (new), `tests/test_run_memory.py` (new)
- Skills: onion-architecture
- Do: `MemoryModel(base_mib: float, m1_mib_per_bar: float, other_mib_per_bar: float)` (frozen dataclass); `MODEL`, provisional until 2.4: base 150, M1 1.4 KB, other 50 B per bar, in MiB (spec 1.3). `m1_bar_count(rows: Sequence[Row], rule: ServerTimeRule, first: date, last: date, calendar_last: date, now: datetime) -> int` by AC-7: rows keyed by the server date of `valid_from`; a day whose server midnight (UTC) is after `now` counts 0; a day after `calendar_last`, with no row or `unknown` counts 1440; `closed` 0; `open` 1440 minus the whole minutes from `break_start` to `break_end` when both are set. `estimate_mib(n: int, lowest: Timeframe, model: MemoryModel = MODEL) -> int`, rounded up; M1 uses `m1_mib_per_bar`, any other lowest timeframe `other_mib_per_bar`. `memory_warning(estimate: int, n: int, limit: int) -> str | None`: the AC-8 text with plain integers, None at or below the limit. Tests with a hand-made model and rows: an open day with a 22:54–23:01 break (1433), a closed day, an unknown day, a day with no row, a day after `calendar_last`, an `open` day that starts after `now` (0), a DST-change day (still 1440), a period that has not started (0, so `base`), M1 against H1 and D1, an estimate that is already a whole number, the limit equal to and one below the estimate.
- Check: `uv run pytest -q -x --tb=short tests/test_run_memory.py`

### 2.2 [x] Warn from `bt run` and `bt rerun`
- Covers: AC-4, AC-5, AC-8, AC-9, AC-10, AC-11, AC-12
- Files: `src/backtester/app/backtest.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/test_bt_run.py` (change), `tests/test_bt_rerun.py` (change)
- Skills: onion-architecture
- Do: `run_backtest(..., memory_limit_mib: int | None = None)`: when set, right after the coverage notes and before `_specs` (the first step that may reach the terminal), count with the symbol's `calendar_rows`, the accepted request's `from_day` and `to_day`, `calendar_last_day(calendar.info.last_utc, rule)` (moved up from below) and `now`, and pass a warning to `progress`. In `cli.py`, `_memory_limit() -> int | None` runs first in `_execute`: unset or empty prints `RUN_MEMORY_MIB not set; no memory check` to stderr and returns None; a value that does not fullmatch `[1-9][0-9]*` raises `SettingsError(f"bad RUN_MEMORY_MIB: {escaped}")` (1.8). Tests: bad values `0`, `08`, `-1`, `1.5`, `abc`, `1\x002` exit 1 with no bridge op; unset and empty print the notice and run; `1` prints the warning with the hand-counted `n`; the limit at the estimate prints nothing; the warning comes after the accepted short-history warning and a coverage note, and before the first `fetched` line; `bt rerun` warns for its stored period and for `--from`/`--to`; the same run with `1` and with `1000000` stores equal files and exits 0 both times (compared as `test_second_run_makes_no_bridge_call_and_gives_identical_files` does).
- Check: `uv run pytest -q -x --tb=short tests/test_bt_run.py tests/test_bt_rerun.py`

### 2.3 [x] Pass the setting to the `app` service and name a killed `bt`
- Covers: AC-1, AC-2, AC-3, AC-13
- Files: `compose.yaml` (change), `deploy/targets/local.env.example` (change), `deploy/targets/server.env.example` (change), `bt.sh` (change), `tests/test_mt5_compose.py` (change), `tests/test_bt_script.py` (change)
- Skills: deploy-ops
- Do: `app` gets `RUN_MEMORY_MIB: ${RUN_MEMORY_MIB:-}` with a comment citing D-1 (1.6). `local.env.example` gets a comment ("8192 MiB of the 31 GiB host, D-3") and `RUN_MEMORY_MIB=8192`; `server.env.example` a comment ("the host's 3.3 GiB minus 1 GiB for mt5, api, refdata and the OS, D-3") and `RUN_MEMORY_MIB=2300`. `bt.sh`: when `dc run` exits 137, print `bt was killed (exit 137): out of memory?` to stderr, then exit 137. Tests: `HOST_VARS` gains `RUN_MEMORY_MIB` (spec 6.6); the `app` environment holds `RUN_MEMORY_MIB` empty without the line (AC-2) and with the value when the target file has it (AC-1); `test_ac19_example_target_files_name_every_variable_with_empty_secrets` lists the two values, local above server; the fake `docker` exiting 137 gives the line and 137, exit 1 gives no line.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5_compose.py tests/test_bt_script.py`

### 2.4 [x] Measure run memory on local and set the constants
- Covers: AC-14, AC-15, AC-16 (on `local`; the server run is the founder's, 1.9)
- Files: `src/backtester/domain/runs/memory.py` (change)
- Skills: deploy-ops
- Do: `./deploy.sh local`, then each run twice and the second one (M1 cache warm) measured, from the project dir: `docker compose --env-file deploy/targets/local.env --profile cli run --rm -e RUN_MEMORY_MIB=1 app python -c "import resource, subprocess, sys; c = subprocess.run(['bt', *sys.argv[1:]]).returncode; print('maxrss_kib', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss, file=sys.stderr); sys.exit(c)" run strategies/sample_ma_cross/<config> --from <day> --to 2025-12-31`, where `n` comes from the warning. Runs: `eurusd_m1.json` and `eurusd_h1.json` from 2025-01-01, 2024-01-01 and 2022-01-01. Fit one `base` and the two `per_bar` values by least squares (a scratch script, stdlib, not committed), write them into `MODEL`, and replace the "provisional" note with a comment listing the six runs (config, period, `n`, peak MiB). Then the check run: `eurusd_m1.json` 2021-01-01–2025-12-31, peak within 10 % of its estimate (1.10). Then AC-16's command on local: `RUN_MEMORY_MIB=2300 ./bt.sh local run strategies/sample_ma_cross/eurusd_m1.json --from 2020-01-01 --to 2025-12-31` prints the AC-8 warning and is stopped with SIGTERM once it shows. Report every number for the AC-14 entry, which implement writes at Finish.
- Check: `uv run pytest -q -x --tb=short tests/test_run_memory.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_mt5_compose.py`
- AC-2 — `uv run pytest -q tests/test_mt5_compose.py tests/test_bt_script.py`
- AC-3 — `uv run pytest -q tests/test_mt5_compose.py`
- AC-4 — `uv run pytest -q tests/test_bt_run.py`
- AC-5 — `uv run pytest -q tests/test_bt_run.py`
- AC-6 — `uv run pytest -q tests/test_run_memory.py`
- AC-7 — `uv run pytest -q tests/test_run_memory.py`
- AC-8 — `uv run pytest -q tests/test_run_memory.py tests/test_bt_run.py`
- AC-9 — `uv run pytest -q tests/test_run_memory.py tests/test_bt_run.py`
- AC-10 — `uv run pytest -q tests/test_bt_run.py`
- AC-11 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-12 — `uv run pytest -q tests/test_bt_run.py`
- AC-13 — `uv run pytest -q tests/test_bt_script.py`
- AC-14 — `backtester/INSIGHTS.md` holds one entry with the six local peaks of step 2.4, the fitted `base` and both `per_bar` values, matching `MODEL` in `src/backtester/domain/runs/memory.py`; the server number of AC-15 is added when the founder sends it (1.9)
- AC-15 — server, by the founder after `./deploy.sh server`: `eurusd_m1.json` 2021-01-01–2025-12-31 with a warm M1 cache peaks within 10 % of its estimate; implement shows the same on `local` in step 2.4
- AC-16 — server, by the founder after adding the AC-3 line to `deploy/targets/server.env` and `./deploy.sh server`: the AC-16 command prints the AC-8 warning; implement shows the same on `local` in step 2.4

## 4. Open findings

_None._
