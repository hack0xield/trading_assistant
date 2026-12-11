# Plan: B1 Margin Zone E50 chain: a child zone after each take profit, limit retest, run D

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-mz-e50-chain` · Workflow: single-agent · Chunks: 2.1–2.3 | 2.4 | 2.5 | 2.6

## 1. Constraints

- 1.1 Onion layers: the child zone, mode and chain rules are pure `domain` code in `margin_zone_e50/rules.py`; the strategy reads only its context. No `mock.patch` of internals; in-memory datasets at the context — skill `onion-architecture`, ARCH-4.1–4.3
- 1.2 No look-ahead: a child is known from the step where the strategy sees the take profit, and P is the bid close of the newest M1 bar closed at that step (D-2). The MZ0 cancel of AC-12 checks only M1 bars that close at steps after the limit was placed, never the take-profit bar (source §14.3). Daily closes of a `chain cross` are known strictly after the child (AC-15, 6.2) — ARCH-7.5
- 1.3 With `chain` false, nothing changes: the same orders, signals, chart elements, trades and metrics as version 1 (AC-3). Step 2.1 pins version 1's output of the golden case before any strategy code changes — founder, planning 2026-12-11
- 1.4 A child zone never marks a regular zone version as used, and a pending child limit is not "an entry pending" for the regular gate: AC-18 lets a regular entry through when core AC-18 and AC-19 would allow it if no child were pending — AC-18, D-5, founder, planning 2026-12-11
- 1.5 A child in mode `ended` records `chain zone` and `chain target reached` but no `Chain E50` or `Chain zone` value: it is never pending (AC-19) — founder, planning 2026-12-11
- 1.6 A child limit fills at E50 or better, always on the anchor's side of MZ0, so the simulated broker cannot reject it `invalid_stops`; AC-13 is tested with `insufficient_margin` only — `src/backtester/domain/execution/broker.py` `_enter`, founder, planning 2026-12-11
- 1.7 A strategy sees an exit only at the next step, and an entry filled at the open can exit at its take profit in the same bar: the child is made wherever `_follow_position` learns of a `take_profit` trade, including its "filled and out again in one step" branch — `backtester/INSIGHTS.md` 2026-12-11, `margin_zone_e50/strategy.py` `_follow_position`
- 1.8 Expected values come from the spec (source §14.5 through AC-20) or hand calculations on the synthetic series of `tests/test_mz_e50_strategy.py`. That series' short trade (H = 1.102, dFMZ 0.01, dIMZ 0.011, E50 1.09675, TP 1.092) gives the child anchor 1.09675, MZ0 1.08675, MZ100 1.08575, MZ50 1.08625, E50 1.0915; a take-profit bar closing at or above 1.0915 gives `daily`, between 1.08675 and 1.0915 `limit`, at or below 1.08675 `ended` — skill `onion-architecture` Testing
- 1.9 A test over 0.2 s is marked `slow` (the golden runs, the AC-22 cut test) — `backtester/pyproject.toml` markers, `backtester/CLAUDE.md`
- 1.10 `ENGINE_VERSION` stays `"4"`: no fill, column or metric changes. The type goes to version 2, in step 2.5 (not earlier: the golden test needs the current version's result), so its new result is `tests/golden/margin_zone_e50/v2/engine-4/`, written once with `uv run python tests/golden.py write margin_zone_e50`; `v1/engine-4/` stays for AC-3 — `tests/golden.py`, `backtester/INSIGHTS.md` 2026-12-09 golden entry
- 1.11 `implement` deploys only to `local`. It runs AC-23's and AC-24's commands on `local` (step 2.5), measures run D's peak memory, and stops and asks the founder when it peaks above 2.4 GiB (the server has 3.3 GiB). The founder runs both on `server` after merge and deploy; the spec stays `in progress` after the Finish report until the founder reports the server run, then `implement` sets `done` and deletes this plan — founder, planning 2026-12-11
- 1.12 One golden set (D-8): the case moves to EURUSD broker days 2022-02-02..2022-04-29. Its version 1 result (`v1/engine-4/` and `V1_TABLE_HASHES`) is made once by version 1's code, the tree of commit `2abe151`, on the new case's bars; this is the only allowed rewrite of a stored result. The version 2 result is written by the current code. Subagents run only read-only git, so the main session exports that tree — D-8, 8.7, root `CLAUDE.md` Rules
- 1.13 Don't shorten the window's start: a 2022-03-01 start gives one trade (the ZigZag needs 100 H4 bars). Server day 2022-02-02 begins 2022-02-01 22:00 UTC, so the run touches only the UTC months 2022-02..2022-04 — D-8, measured on `local` 2026-12-11
- 1.14 Result docs: `backtester/INSIGHTS.md`'s 2026-12-10 entry "The golden case uses 2022-10..12 (3 trades)" names the new window, 2022-02-02..2022-04-29 with run D's four trades, and says a window has to start a few weeks before its first wanted trade (ZigZag warm-up, 1.13) — `implement` Finish, `docs/README.md` 8.5

## 2. Steps

### 2.1 [x] Pin version 1's output of the golden case
- Covers: AC-3
- Files: `tests/golden.py` (change), `tests/test_golden.py` (change)
- Skills: onion-architecture
- Do: `golden.case_outputs(tmp: Path) -> dict[str, list[dict]]`: the rows of `orders.parquet`, `signals.parquet` and `elements.parquet` of the one run folder `run_case` wrote under `tmp`, times as ISO UTC strings (`_row`). A `slow` test `test_chain_off_gives_the_version_1_result` runs the golden case with `params` set explicitly to `{"take_profit": "mz0", "early_exit": true}` (no `chain`, so it holds before and after step 2.5's version bump), asserts `golden._difference` against `v1/engine-4/` is None, and asserts the SHA-256 of each table's `json.dumps(rows, sort_keys=True)` equals a constant computed now, on version 1 code, before anything else changes.
- Check: `uv run pytest -q -x --tb=short tests/test_golden.py -k version_1`

### 2.2 [x] Write the child zone and mode rules
- Covers: AC-4, AC-5, AC-7, AC-20
- Files: `src/backtester/domain/strategy/margin_zone_e50/rules.py` (change), `tests/test_mz_e50_rules.py` (change)
- Skills: onion-architecture
- Do: `ZoneVersion` gains `depth: int = 0` (0 for a regular zone). `child_zone(parent: ZoneVersion, known: datetime) -> ZoneVersion`: anchor = `parent.e50`, dFMZ = `|parent.anchor − parent.mz0|`, dIMZ = `|parent.anchor − parent.mz100|`, same direction, `depth = parent.depth + 1`, levels by `build_zone`, unrounded. `ChainMode = Literal["limit", "daily", "ended"]`; `chain_mode(zone, p: float) -> ChainMode` per AC-7 (equality: at E50 `daily`, at MZ0 `ended`). `EntryGate.filled` adds to `_used` only for depth 0 (1.4). Tests: source §14.5 short and long (AC-20: levels, P = 90 → `daily`, P = 89 → `limit`, P = 111 long → `limit`, `stops(89.5, child, "mz0", 2)` = `(95.25, 84.75)`, long `stops(110.5, …)` SL 104.75; limit price `round(child.e50, digits)`); depth 1 from a regular parent, 2 from a child; P exactly at E50 and at MZ0, P beyond MZ0; a child fill does not use up a regular version.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_rules.py`

### 2.3 [x] Add `chain` and run the daily mode
- Covers: AC-1, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-15, AC-16, AC-17, AC-19
- Files: `src/backtester/domain/strategy/margin_zone_e50/strategy.py` (change), `tests/test_mz_e50_chain.py` (new), `tests/test_mz_e50_strategy.py` (change)
- Skills: onion-architecture
- Do: `MarginZoneE50Params.chain: bool = False` (category `Entry`); `version` stays 1 until step 2.5 writes the version 2 golden result, so `./check.sh` passes at this chunk's end; `chart_elements` adds `Chain E50` (`line`) and `Chain zone` (`zone`) only when `params.chain`. Chain state, the interface step 2.4 builds on: `self._child: ZoneVersion | None` (pending, or with an open trade), `self._child_mode: ChainMode | None`, `self._child_order: int | None` (the pending limit's id), `self._open` keeps the zone of the open trade, regular or child. In `_follow_position`, a `take_profit` trade with `chain` on → `child_zone(self._open, ctx.time)`, P = `ctx.bars(M1)[-1].close`, mode, signal `chain zone` at `round(e50)` with `depth <n>, <mode>, MZ0 <price>, MZ100 <price>` (prices rounded to digits); `ended` → `chain target reached` at P, `at creation`, chain ends. Any other exit ends the chain (AC-6). Mode `daily`: `cross(prev, close, child)` with a `true cross` → signal `chain cross`, market order with `tp` = MZ0 rounded (AC-15) through `_awaiting` (the existing stops path sets `2E − MZ100`, the `take_profit` target and an `EarlyExit` on the child's E50, AC-17); a rejection leaves the child pending (AC-16). Record `Chain E50` and `Chain zone` (MZ100 to MZ0) at creation and at each H4 close while pending or open (AC-19, 1.5). Tests on the synthetic series (1.8), importing its helpers from `test_mz_e50_strategy`: a TP makes one child with the levels of 1.8 and the signal text; SL, early exit and end of run make none; `daily` entry on the next two closes, not on a close at the creation step (6.2); rejected `chain cross` then a later one enters; a child TP makes a depth-2 child; the elements' used values. The schema test adds `chain`.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_chain.py tests/test_mz_e50_strategy.py`

### 2.4 [x] Add the limit mode and the priority rules
- Covers: AC-11, AC-12, AC-13, AC-14, AC-18, AC-22
- Files: `src/backtester/domain/strategy/margin_zone_e50/strategy.py` (change), `tests/test_mz_e50_chain.py` (change)
- Skills: onion-architecture
- Do: Mode `limit` → `sell_limit`/`buy_limit` at `round(e50)` with `tp` = MZ0 rounded, no `sl` or expiry, id in `_child_order` (AC-11). Each step while it is pending: gone with a new position → the fill (stops as AC-17); gone with no position and no new trade → rejected, chain ends (AC-13, 1.6); else an M1 bar of this step reaching MZ0 on the bid → `ctx.cancel`, `chain target reached` at MZ0 rounded, `before fill`, chain ends (AC-12, 1.2). The regular gate ignores the child's limit (1.4); a regular entry it allows while a child is pending → cancel the limit if any, `chain superseded` at the second close's price, chain ends, then the regular order; a `chain cross` at that step places nothing (AC-18, D-5). Tests: limit placement and fill, the fill's stops; MZ0 before the fill; a fill in a bar that also reaches MZ0 keeps the trade with `ambiguous` true and no take profit in that bar (AC-14); `insufficient_margin` through a small account; supersede from `limit` and from `daily`, and a regular `true cross` the gate refuses leaves the child (6.4); the end-of-run cancel (6.8). AC-22 (`slow`): scenarios with `chain: true` in `limit` and `daily` mode, cut at several step times, give the same orders, signals and used values up to each cut (`made_by` of `test_mz_e50_strategy`).
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_chain.py`

### 2.5 [x] Add the run D configs, the version 2 golden result and run D on local
- Covers: AC-1, AC-2, AC-21, AC-23, AC-24
- Files: `src/backtester/domain/strategy/margin_zone_e50/strategy.py` (change), `strategies/margin_zone_e50/eurusd_d.json`, `gbpusd_d.json`, `xauusd_d.json` (new), `tests/test_mz_e50_configs.py` (change), `tests/golden/margin_zone_e50/case/config.json` (change), `tests/golden/margin_zone_e50/v2/engine-4/trades.json`, `metrics.json` (new, by the write command), `tests/test_golden.py` (change)
- Skills: onion-architecture
- Do: `MarginZoneE50.version = 2` (AC-1). Each `_d` config is its symbol's `_c` config with `"chain": true` in `params`; the config test covers twelve files, with `RUNS` gaining `d`. The case config gets `"chain": true`; then `uv run python tests/golden.py write margin_zone_e50`. A `slow` test asserts the registered version is 2, runs the case and finds at least one `chain zone` signal through `golden.case_outputs` (AC-21). Then on `local`: `./deploy.sh local`, `./bt.sh local run strategies/margin_zone_e50/eurusd_d.json` (exit 0, at least one `chain zone` signal in `signals.parquet`, `record.json` names `margin_zone_e50` version 2, peak memory measured, 1.11), `./bt.sh local rerun <run_id>` and compare both `metrics.json`.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_configs.py tests/test_strategy_configs.py tests/test_golden.py`

### 2.6 [x] Move the golden case to 2022-02..04 and rebuild its version 1 and 2 results
- Covers: AC-3, AC-21
- Files: `tests/golden/margin_zone_e50/case/m1.parquet`, `broker.json`, `config.json` (change), `tests/golden/margin_zone_e50/v1/engine-4/trades.json`, `metrics.json` (rewritten once by `2abe151`, 1.12), `tests/golden/margin_zone_e50/v2/engine-4/trades.json`, `metrics.json` (rewritten), `tests/test_golden.py` (change)
- Skills: onion-architecture
- Do: (a) The case. `m1.parquet`: the rows of `local`'s price cache `/app/data/price-cache/metaquotes-demo/EURUSD/M1/2022-02.parquet`, `2022-03.parquet`, `2022-04.parquet` (copied out of `backtester-refdata-1` with `docker cp`), in time order, written with `price_cache.SCHEMA` and zstd; 91,802 bars, about 1.56 MB, under `golden.MAX_BARS_BYTES`. `broker.json`: profile, `instrument_specs` and `cme_margins` unchanged (its 20 `EC` rows cover the window, the 2022-02-25 change included); `trading_calendar` rows replaced by the local dataset's rows that cover the run, from a few days before 2022-02-01 22:00 UTC to after 2022-04-29, as the current case's rows start 2022-09-29 for a 2022-10-02 start (`tests/golden.py` docstring); the dataset's `version`, `source`, `source_sha256` and `imported_utc` as the local store gives them. `config.json`: `period` 2022-02-02 to 2022-04-29, `params` unchanged (`chain: true`). (b) Version 1 result, by the main session before it starts the chunk, which then gets the export's path: `git archive 2abe151 backtester | tar -x -C <tmp>` in the session's scratchpad; copy the new `m1.parquet` and `broker.json` into `<tmp>/backtester/tests/golden/margin_zone_e50/case/`, and the new `config.json` without `chain` (version 1's schema has no such parameter); delete `<tmp>/backtester/tests/golden/margin_zone_e50/v1/engine-4/*.json` (write refuses to overwrite); from `<tmp>/backtester` run `PYTHONPATH=src <repo>/backtester/.venv/bin/python tests/golden.py write margin_zone_e50`, after checking that `import backtester` resolves under `<tmp>` with that `PYTHONPATH` (`backtester/CLAUDE.md` gotcha; `pyproject.toml` and `uv.lock` are unchanged since `2abe151`). Copy the two files over the repo's `v1/engine-4/`. With the same tree and interpreter, a throwaway scratchpad script runs `golden.run_case` on that case with `params` `V1_PARAMS` and computes, for each of `orders`, `signals`, `elements`, the SHA-256 of `json.dumps(rows, sort_keys=True)` of the run folder's rows through `golden._row` (what `case_outputs` does; `2abe151` has no `case_outputs`): these are the new `V1_TABLE_HASHES`. (c) Version 2 result: delete the untracked `v2/engine-4/*.json` (old case), run `uv run python tests/golden.py write margin_zone_e50`. Its trades must be run D's four trades of the window (run `01M9H6Y1Y8R1JFBKQSGWG6FQCF`): long 2022-02-27 → `signal`; short 03-21 → `take_profit`; `chain cross` short 04-05 21:00 → `take_profit`; depth-2 `chain cross` short 04-12 21:00 → `stop_loss` 04-21. Any other result is a question for the founder. (d) Tests: `test_version_2_is_registered_and_the_case_makes_a_chain_zone` asserts AC-21's three conditions: a chain trade is one whose `entry_time` equals a `chain cross` signal's time (trades have no chain columns, D-7; checked on run `01M9H6Y1Y8R1JFBKQSGWG6FQCF`), one closes `take_profit`, one `stop_loss`, and a `chain zone` signal's text starts `depth 2, `. `test_chain_off_gives_the_version_1_result` gets the new `V1_TABLE_HASHES`; it already compares with `v1/engine-4/` (AC-3). `test_the_margin_zone_case_is_small_and_names_its_data` asserts the new period; `test_the_harness_reads_the_months_the_period_touches` uses a period into 2022-05 (`TerminalBuilt`) and one in 2022-03 that runs, with its comment naming 2022-02 to 2022-04.
- Check: `uv run pytest -q -x --tb=short tests/test_golden.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_mz_e50_strategy.py tests/test_mz_e50_chain.py tests/test_golden.py`
- AC-2 — `uv run pytest -q tests/test_mz_e50_configs.py tests/test_strategy_configs.py`
- AC-3 — `uv run pytest -q tests/test_golden.py -k version_1` — compares with the `v1/engine-4/` result and table hashes made by `2abe151`'s code on the 2022-02..04 case (step 2.6)
- AC-4 — `uv run pytest -q tests/test_mz_e50_rules.py tests/test_mz_e50_chain.py`
- AC-5 — `uv run pytest -q tests/test_mz_e50_rules.py tests/test_mz_e50_chain.py`
- AC-6 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-7 — `uv run pytest -q tests/test_mz_e50_rules.py tests/test_mz_e50_chain.py`
- AC-8 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-9 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-10 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-11 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-12 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-13 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-14 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-15 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-16 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-17 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-18 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-19 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-20 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-21 — `uv run pytest -q tests/test_golden.py` — the 2022-02..04 case with `chain: true` holds a `chain cross` trade closed `take_profit`, a depth-2 `chain zone` and a `chain cross` trade closed `stop_loss`, and equals `v2/engine-4/` (step 2.6)
- AC-22 — `uv run pytest -q tests/test_mz_e50_chain.py`
- AC-23 — server, by the founder after merge and deploy: `./bt.sh server run strategies/margin_zone_e50/eurusd_d.json` exits 0 and stores a run with a `chain zone` signal whose record gives `margin_zone_e50` version 2; implement shows the same on `local` in step 2.5 and reports the peak memory
- AC-24 — server, by the founder after merge and deploy: `./bt.sh server rerun <run_id>` gives an equal `metrics.json`; implement shows the same on `local` in step 2.5

## 4. Open findings

- [x] R1.1 requirement: `chain cross` is recorded while a daily child's trade is open, not only while the child is pending (AC-15, AC-10) — `margin_zone_e50/strategy.py:166-169`
- [x] R1.2 correctness: a P exactly at the child's E50 gives `limit` instead of `daily` through float noise in the unrounded levels (AC-7); the test pins the wrong value — `rules.py` `chain_mode`, `tests/test_mz_e50_chain.py:93`
- [x] R1.3 test gap: no test of a regular `true cross` and a child `chain cross` at the same step, where only the regular entry is placed (AC-18, D-5) — `tests/test_mz_e50_chain.py`
- [x] R1.4 spec: the golden case with `chain: true` gives the same trades and metrics as version 1, so it gives no regression cover for chain trades, which D-1 relies on; AC-21 checks only a `chain zone` signal — AC-21, D-1; resolved by spec commit 5aaab4f (AC-3, AC-21, D-8), the work is step 2.6
