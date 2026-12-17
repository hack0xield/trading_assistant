# Plan: B1 Independent positions: hedging account mode, positions with their own stops and tags

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-independent-positions` · Workflow: single-agent · Chunks: 2.1 | 2.2–2.4 opus | 2.5 | 2.6 opus | 2.7 | 2.8

## 1. Constraints

- 1.1 Layers and tests: domain and app stay pure, wiring only in entrypoints, core tests with in-memory fakes, no `mock.patch` of internals — skill `onion-architecture`
- 1.2 Netting stays exactly as it is: same results and files, `ENGINE_VERSION` stays `"4"`, nothing under `tests/golden/` changes, and existing tests keep their assertions — spec AC-2, D-6, 7.2
- 1.3 The stored config (`config_dict`, so `record.json`, `config_sha256`, `record_sha256`) leaves out `account.mode` when it is `netting`, so netting records stay byte-equal and jobs still reuse runs stored before this spec — D-6 (founder, 2026-12-17)
- 1.4 A strategy reads the mode as `ctx.account_mode` (`"netting"` or `"hedging"`) and a type declares hedging with `supports_hedging: ClassVar[bool] = False` on `Strategy` — D-4 (founder, 2026-12-17)
- 1.5 `max_open_positions` and `peak_open_risk_usd` come from one pure function in `domain/metrics/` over a run's trades and order events, after the run, not from per-bar tracking in a broker (the engine skips idle M1 bars, `engine.py` `_feed`); backtests and live runs call the same function — AC-26–AC-28, D-7 (founder, 2026-12-17)
- 1.6 A live hedging run keeps a map from MT5 ticket to position ID and tag in its record's `live` block (beside `strays`); a resumed broker gives each matched position its stored ID, and new IDs continue past the highest stored one — AC-41, D-8 (founder, 2026-12-17)
- 1.7 New fields go after the existing ones with default `None` (`Trade`, `OrderEvent`, `OrderInfo`, `PositionInfo` gets `id` and `tag`), since `LiveRunFiles.load` rebuilds `Trade` positionally — `run_files.py` `LiveRunFiles.load`
- 1.8 Readers of runs stored before this spec answer null for `position_id` and `tag`; `orders_json` (`_page`, `_scan`) fails today on a column an old file lacks, so it must fill nulls — AC-30, spec 6.11
- 1.9 The API only adds fields: regenerate `web/openapi.json` (`uv run python -m backtester.entrypoints.openapi > web/openapi.json`), `web/src/api/schema.ts` (`npm run gen:api` in `web`) and `contract/v1.json` plus `contract/mcp-v1.json` (`uv run python -m backtester.entrypoints.contract --write`); give each new response model a unique name — ARCH-5.1, skill `react-spa` rule 3
- 1.10 Exact pins a new field breaks, which the step that adds it lists in `Files`: a run response field breaks `tests/test_api_runs.py`, `tests/test_api_lists.py`, `tests/test_api_run_tables.py`, `tests/test_api_summary.py`, `web/src/features/run-viewer/runViewerHarness.tsx` `RUN` and `web/src/api/live.test.ts` `msg`; a summary metric `tests/test_run_summary.py` (`len(METRIC_KEYS)`); trades and orders columns `tests/test_run_files.py`, `tests/test_api_runs.py` `ORDER_COLUMNS` — `backtester/INSIGHTS.md` 2026-12-09, 2026-12-14
- 1.11 Every test of a criterion of this spec carries `ip_ac<n>_` in its name, one tag per criterion it proves (`test_ip_ac13_ip_ac14_close_names_one_position`); Vitest tests the same in the test title. Expected values come from the spec or a hand calculation — §3 selects tests by these tags
- 1.12 Every done-spec note this spec needs is already in place (spec-creator, 2026-12-17); a step that finds another done item made untrue adds its note — `docs/README.md` 5.4
- 1.13 pytest marker filters: never `-m "not slow"` alone (it runs the `mt5` tests); `tests/test_broker_properties.py` is `slow` and runs with its path — `backtester/INSIGHTS.md` 2026-12-14
- 1.14 In `LiveBroker`, every MT5 write goes through `_write` and local state changes only on MT5's confirmation; one source per fact — `backtester/INSIGHTS.md` 2026-12-14

## 2. Steps

### 2.1 [ ] Add the account mode and the position surface of the context and both brokers
- Covers: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10
- Files: `src/backtester/domain/strategy/config.py` (change), `src/backtester/domain/execution/costs.py` (change), `src/backtester/domain/strategy/base.py` (change), `src/backtester/domain/execution/broker.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/live_broker.py` (change), `tests/data/pre_hedging/` (new), `tests/test_golden.py` (change), `tests/test_run_config.py` (change), `tests/test_bt_run.py` (change), `tests/test_engine.py` (change), `tests/test_broker.py` (change), `tests/test_live_broker.py` (change)
- Skills: onion-architecture, strategy-type
- Do: First, on the unchanged code, write each golden case's `orders` and `signals` rows to `tests/data/pre_hedging/<type>/` and add an `ip_ac2_` test in `tests/test_golden.py` that compares the pre-spec columns with a fresh run (AC-2). `Account.mode: Literal["netting", "hedging"] = "netting"` with description (AC-1), carried in `AccountSettings.mode`; AC-3 as a `ConfigError("account.mode", "<type> does not support hedging")` before any bridge request; Constraints 1.3, 1.4. `PositionInfo` gains `id: int`, `tag: str | None`; `OrderInfo.tag`, `OrderEvent.position_id`, `OrderEvent.tag`, `Trade.position_id`, `Trade.tag` (1.7). `OrderBroker` gains `positions: list[PositionInfo]` (oldest first), `place(..., tag=None)`, `close(time, volume=None, position=None)`, `set_stops(time, sl, tp, position=None)`. Context: `positions`, `account_mode`, `tag` on the six entry calls checked as AC-7, `position` on `close` and `set_stops` checked as AC-9 and AC-10, and AC-8. Both brokers in netting: the position's ID and tag per AC-5, AC-6, D-3; events and trades carry `tag`, `position_id` null (AC-24, AC-25 values; files in 2.5).
- Check: `uv run pytest -q -x --tb=short tests/test_golden.py tests/test_run_config.py tests/test_bt_run.py tests/test_engine.py tests/test_broker.py tests/test_live_broker.py`

### 2.2 [ ] Hedging mode in the simulated broker
- Covers: AC-11, AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22
- Files: `src/backtester/domain/execution/broker.py` (change), `src/backtester/app/engine.py` (change), `tests/test_broker_hedging.py` (new)
- Skills: onion-architecture
- Do: Positions by ID per D-1, D-3; fills, closes, stops and exits per AC-11–AC-16; the bar order of AC-17 and the flags of AC-18, AC-19 per D-5; end of run AC-20; equity, margin and swaps per AC-21, AC-22. `_idle` counts any position's stops. The netting path keeps its code and results (1.2).
- Check: `uv run pytest -q -x --tb=short tests/test_broker_hedging.py tests/test_broker.py`

### 2.3 [ ] Run the property tests in both modes
- Covers: AC-49, AC-50
- Files: `tests/test_broker_properties.py` (change)
- Skills: onion-architecture, python-testing-patterns
- Do: Draw `account.mode`; in hedging, `close` and `set_stops` name a random open position; add the AC-50 check; the coverage case also makes an opposite entry and a per-position close in hedging; keep 200 examples (`B1-execution` AC-51).
- Check: `uv run pytest -q -x --tb=short tests/test_broker_properties.py`

### 2.4 [ ] Exits per position and `sample_ma_cross` in hedging
- Covers: AC-23, AC-46, AC-47, AC-48, AC-51
- Files: `src/backtester/domain/strategy/parts/exits.py` (change), `src/backtester/domain/strategy/sample_ma_cross.py` (change), `strategies/sample_ma_cross/eurusd_m1_hedging.json` (new), `tests/test_parts_exits.py` (change), `tests/test_sample_ma_cross.py` (change)
- Skills: strategy-type, onion-architecture
- Do: In hedging, `Exits` keeps one state per position ID, drops the states of closed ones and acts through `close` and `set_stops` with `position=` (AC-23); netting keeps today's state key. `sample_ma_cross` sets `supports_hedging = True`, stays version 1 and in hedging places the cross's order and closes nothing (AC-46, AC-47, D-9). Config per AC-48.
- Check: `uv run pytest -q -x --tb=short tests/test_parts_exits.py tests/test_sample_ma_cross.py tests/test_strategy_configs.py tests/test_golden.py`

### 2.5 [ ] Write the new columns and metrics, print the positions line, and pair open positions in the drift check
- Covers: AC-24, AC-25, AC-26, AC-27, AC-28, AC-29, AC-45
- Files: `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/domain/metrics/metrics.py` (change), `src/backtester/app/backtest.py` (change), `src/backtester/entrypoints/cli.py` (change), `src/backtester/domain/runs/drift.py` (change), `tests/test_run_files.py` (change), `tests/test_metrics.py` (change), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change), `tests/test_drift.py` (change), `tests/test_api_runs.py` (change)
- Skills: onion-architecture
- Do: `position_id` (int64) and `tag` (string) after the existing columns of `TRADES_SCHEMA` and `ORDERS_SCHEMA` (AC-24, AC-25, D-6); `RunReader.trades`, `orders_json` and `LiveRunFiles.load` read old files as null (1.7, 1.8). `position_metrics(trades, events, last_m1) -> tuple[int, float | None]` per 1.5, AC-26–AC-28, 6.9, 6.13; `metrics.json` holds the two keys for hedging runs only, outside the `Metrics` dataclass (D-6). `bt run` prints AC-29's line. Drift `_held` returns every position open at the cut-off, by `position_id` in hedging (AC-45); netting unchanged.
- Check: `uv run pytest -q -x --tb=short tests/test_run_files.py tests/test_metrics.py tests/test_run_backtest.py tests/test_bt_run.py tests/test_drift.py tests/test_api_runs.py tests/test_golden.py`

### 2.6 [ ] Hedging live and signal runs
- Covers: AC-36, AC-37, AC-38, AC-39, AC-40, AC-41, AC-42, AC-43, AC-44, AC-52
- Files: `src/backtester/app/live_broker.py` (change), `src/backtester/app/live.py` (change), `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/domain/runs/live_events.py` (change), `tests/test_live_hedging.py` (new), `tests/test_live_events.py` (change)
- Skills: onion-architecture
- Do: In hedging, `LiveBroker` backs each position with one MT5 ticket: entry fills open their own position, `close` and `set_stops` touch that ticket only, an MT5 close records that position's trade (AC-37–AC-40, D-8); no stray or `opposite_position` logic in hedging; netting path unchanged (AC-43, 1.14). Resume per 1.6, AC-41, AC-42; `_open_entry` and `deals_from` cover every stored open position. The signal run's `Broker` gets the mode from `config.account_settings()` (AC-44). Live metrics call 1.5's function for hedging runs. The live record's `live` block holds `open_positions` (`count`, `floating_usd`, `as_of`) for a running hedging run and `position` null (source of AC-53; `RunReader.live_state` reads it). `order_data` adds `position_id` and `tag` (AC-36). Reuse the rigs and fakes of `tests/test_live_run.py`, `tests/test_live_signals.py` and `tests/fakes.py` (`FakeOrderTerminal` already models a hedging account).
- Check: `uv run pytest -q -x --tb=short tests/test_live_hedging.py tests/test_live_events.py tests/test_live_broker.py tests/test_live_run.py tests/test_live_resume.py tests/test_live_signals.py`

### 2.7 [ ] Add the new fields to the API, the events and the contract
- Covers: AC-30, AC-31, AC-53, AC-54, AC-55, AC-56, AC-57
- Files: `src/backtester/entrypoints/api_runs.py` (change), `src/backtester/entrypoints/api_lists.py` (change), `src/backtester/entrypoints/api_stream.py` (change), `src/backtester/entrypoints/api_events.py` (change), `src/backtester/entrypoints/mcp_server.py` (change), `src/backtester/domain/runs/summary.py` (change), `web/openapi.json` (change), `web/src/api/schema.ts` (change), `contract/v1.json` (change), `contract/mcp-v1.json` (change), `tests/test_api_runs.py` (change), `tests/test_api_lists.py` (change), `tests/test_api_run_tables.py` (change), `tests/test_api_summary.py` (change), `tests/test_run_summary.py` (change), `tests/test_api_live_view.py` (change), `tests/test_mcp_live.py` (change), `tests/test_contract.py` (change), `web/src/features/run-viewer/runViewerHarness.tsx` (change), `web/src/api/live.test.ts` (change)
- Skills: onion-architecture, react-spa
- Do: `TradeOut` and `OrdersColumnsOut` gain `position_id` and `tag` (AC-30); `METRIC_KEYS` gains the two metrics, so summary and compare hold them (AC-31); `MetricsOut` of `RunOut` names them, so the UI type has them (AC-32). `RunOut`, `RunRowOut` and the summary's `since` gain `open_positions: OpenPositionsOut | None` with `count`, `floating_usd`, `as_of` (AC-53–AC-55, D-10); `EventOrderOut` gains `position_id` and `tag` (AC-36). The `list_live_runs` description names open positions (AC-56). Regenerate per 1.9 (AC-57); fix the pins of 1.10.
- Check: `uv run pytest -q -x --tb=short tests/test_api_runs.py tests/test_api_lists.py tests/test_api_run_tables.py tests/test_api_summary.py tests/test_run_summary.py tests/test_api_live_view.py tests/test_mcp_live.py tests/test_contract.py tests/test_openapi_schema.py tests/test_mcp_contract.py`

### 2.8 [ ] Show the new stats, columns and open positions in the run viewer and on the Runs page
- Covers: AC-32, AC-33, AC-34, AC-35, AC-58, AC-59, AC-60
- Files: `web/src/features/run-viewer/KeyStats.tsx` (change), `web/src/features/run-viewer/TradesTable.tsx` (change), `web/src/features/run-viewer/OrdersTable.tsx` (change), `web/src/features/runs/LiveNow.tsx` (change), `web/src/lib/i18n.tsx` (change), `web/src/features/run-viewer/KeyStats.test.tsx` (change), `web/src/features/run-viewer/RunTabs.test.tsx` (change), `web/src/features/runs/LiveNow.test.tsx` (change), `web/src/chart/series.test.ts` (change)
- Skills: react-spa, ui-design, web-design-guidelines
- Do: Stats after `B2-run-panels` AC-17's, on the desktop row and the phone grid (AC-32); Position and Tag columns only where a value exists, placeholder column counts to match, tags as plain text (AC-33, spec 9.1); a `series.test.ts` case with overlapping long and short trades proves each draws from its own values (AC-34; `tradeSegments` is already per trade); a running hedging run's Open P&L, `<n> open` and Live now cells from `open_positions` (AC-58–AC-60); English and Russian labels (AC-35). Use the existing `Stat` pattern; a need `DESIGN.md` doesn't cover goes to its Known Gaps (skill `ui-design`).
- Check: `cd web && npm run test -- src/features/run-viewer/KeyStats.test.tsx src/features/run-viewer/RunTabs.test.tsx src/features/runs/LiveNow.test.tsx src/chart/series.test.ts src/lib/i18n.test.tsx`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_run_config.py -k ip_ac1_`
- AC-2 — `uv run pytest -q tests/test_golden.py`
- AC-3 — `uv run pytest -q tests/test_bt_run.py -k ip_ac3_`
- AC-4 — `uv run pytest -q tests/test_engine.py -k ip_ac4_`
- AC-5 — `uv run pytest -q tests/test_broker.py -k ip_ac5_`
- AC-6 — `uv run pytest -q tests/test_engine.py -k ip_ac6_`
- AC-7 — `uv run pytest -q tests/test_engine.py -k ip_ac7_`
- AC-8 — `uv run pytest -q tests/test_engine.py -k ip_ac8_`
- AC-9 — `uv run pytest -q tests/test_engine.py -k ip_ac9_`
- AC-10 — `uv run pytest -q tests/test_engine.py -k ip_ac10_`
- AC-11 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac11_`
- AC-12 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac12_`
- AC-13 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac13_`
- AC-14 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac14_`
- AC-15 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac15_`
- AC-16 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac16_`
- AC-17 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac17_`
- AC-18 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac18_`
- AC-19 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac19_`
- AC-20 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac20_`
- AC-21 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac21_`
- AC-22 — `uv run pytest -q tests/test_broker_hedging.py -k ip_ac22_`
- AC-23 — `uv run pytest -q tests/test_parts_exits.py -k ip_ac23_`
- AC-24 — `uv run pytest -q tests/test_run_backtest.py -k ip_ac24_`
- AC-25 — `uv run pytest -q tests/test_run_backtest.py -k ip_ac25_`
- AC-26 — `uv run pytest -q tests/test_metrics.py -k ip_ac26_`
- AC-27 — `uv run pytest -q tests/test_metrics.py -k ip_ac27_`
- AC-28 — `uv run pytest -q tests/test_metrics.py -k ip_ac28_`
- AC-29 — `uv run pytest -q tests/test_bt_run.py -k ip_ac29_`
- AC-30 — `uv run pytest -q tests/test_api_runs.py -k ip_ac30_`
- AC-31 — `uv run pytest -q tests/test_api_summary.py -k ip_ac31_`
- AC-32 — `cd web && npm run test -- src/features/run-viewer/KeyStats.test.tsx -t ip_ac32_`
- AC-33 — `cd web && npm run test -- src/features/run-viewer/RunTabs.test.tsx -t ip_ac33_`
- AC-34 — `cd web && npm run test -- src/chart/series.test.ts -t ip_ac34_`
- AC-35 — `cd web && npm run test -- src/features/run-viewer/KeyStats.test.tsx src/features/runs/LiveNow.test.tsx src/features/run-viewer/RunTabs.test.tsx -t ip_ac35_`
- AC-36 — `uv run pytest -q tests/test_live_events.py -k ip_ac36_`
- AC-37 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac37_`
- AC-38 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac38_`
- AC-39 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac39_`
- AC-40 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac40_`
- AC-41 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac41_`
- AC-42 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac42_`
- AC-43 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac43_`
- AC-44 — `uv run pytest -q tests/test_live_hedging.py -k ip_ac44_`
- AC-45 — `uv run pytest -q tests/test_drift.py -k ip_ac45_`
- AC-46 — `uv run pytest -q tests/test_sample_ma_cross.py -k ip_ac46_`
- AC-47 — `uv run pytest -q tests/test_sample_ma_cross.py -k ip_ac47_`
- AC-48 — `uv run pytest -q tests/test_sample_ma_cross.py -k ip_ac48_`
- AC-49 — `uv run pytest -q tests/test_broker_properties.py -k ip_ac49_`
- AC-50 — `uv run pytest -q tests/test_broker_properties.py -k ip_ac50_`
- AC-51 — On the server after the merge: `./deploy.sh server`, then `./bt.sh server run strategies/sample_ma_cross/eurusd_m1_hedging.json --from 2025-01-01 --to 2025-03-31` exits 0, prints `positions: max open` of at least 2, and its trades hold an overlapping long and short (stage end, not a merge gate).
- AC-52 — On the server after the merge, while EURUSD trades: start the hedging config live, see two MT5 positions with their own stops within 1 h, deploy again and see the same IDs, then `bt live stop` leaves no MT5 order or position (stage end, not a merge gate).
- AC-53 — `uv run pytest -q tests/test_api_live_view.py -k ip_ac53_`
- AC-54 — `uv run pytest -q tests/test_api_live_view.py -k ip_ac54_`
- AC-55 — `uv run pytest -q tests/test_api_summary.py -k ip_ac55_`
- AC-56 — `uv run pytest -q tests/test_mcp_live.py -k ip_ac56_`
- AC-57 — `uv run pytest -q tests/test_contract.py -k ip_ac57_`
- AC-58 — `cd web && npm run test -- src/features/run-viewer/KeyStats.test.tsx -t ip_ac58_`
- AC-59 — `cd web && npm run test -- src/features/run-viewer/KeyStats.test.tsx -t ip_ac59_`
- AC-60 — `cd web && npm run test -- src/features/runs/LiveNow.test.tsx -t ip_ac60_`

## 4. Open findings

_None._
