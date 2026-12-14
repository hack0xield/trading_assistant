# Plan: B3 Live runner: live and signal runs on the demo account

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feat/b3-live-runner` · Workflow: multi-agent · Chunks: 2.4 opus | 2.5 opus | 2.6 opus | 2.7 | 2.8

## 1. Constraints

- 1.1 Cut the branch from `main` only after `B6-open-access` and `docs/b3-live-runner-spec` are merged: AC-47 extends B6-open-access's `DELETE /api/v1/strategies/{type}/{name}`. If either is not on `main`, `implement` stops and tells the founder (founder, 2026-12-14).
- 1.2 Orders reach MT5 only on the demo account, and the check lives in the core use case so no wiring skips it: spec 7.1, `ARCH-7.2`, `ARCH-4.3`, `backtester/main-spec` 4.6.3. A signal run sends no MT5 write (AC-23). Every MT5 order of a run carries its magic number (AC-25, AC-26).
- 1.3 Onion layers: ports in `app/` owned by the use case that calls them, adapters thin, wiring only in `entrypoints/`; `domain` and `app` read no clock and sleep no time: pass `now`, `sleep` and `monotonic` in (`ARCH-4.1`, `ARCH-4.3`, `ARCH-7.4`) — skill `onion-architecture`. Linux code never imports `MetaTrader5` (`ARCH-3.5`); the bridge keeps a fixed operation list (`B0-mt5-bridge` D-1).
- 1.4 Same engine in every mode (`ARCH-4.4`, `backtester/main-spec` D-2): the engine refactor keeps every golden result and `tests/test_golden.py` unchanged.
- 1.5 Founder's technical choices (2026-12-14): the `live` service runs a supervisor and one child process per run, like `worker`; a running run rewrites each changed file of its folder after each step through a temp file and `os.replace`, and writes nothing once it ends (D-1); magic numbers come from a counter in the SQLite live-run table and are stored in the run record; no bridge priority for live requests in this spec.
- 1.6 Each criterion's test has `ac_<n>_` in its name (e.g. `test_ac_24_signal_run_matches_engine`), so the Verification `-k` selects exactly it.
- 1.7 Known pins (`backtester/INSIGHTS.md`): a `catalog.SCHEMA_VERSION` bump breaks `tests/test_catalog.py` and `tests/test_run_index.py`; a new compose env var breaks `tests/test_mt5_compose.py` (`slow`); a new `record.json` key reaches the API only through `RecordOut` (`api_runs.py`); `contract/v1.json` changes only by `contract --write`; a fake `sleep` must advance the fake `monotonic`; bridge ops in tests are counted from `bridge.out`; run IDs in fixtures are 26 Crockford characters.
- 1.8 Times `bt` prints are in `BT_TIMEZONE` (`ARCH-7.6`); MT5 server times become UTC only in `adapters/mt5/client.py` (`ARCH-7.6`, `ARCH-3.10`).
- 1.9 `done` specs: `B0-mt5-bridge` AC-1, AC-5, `B2-run-panels` AC-39 and `B1-run-store` D-1 already carry their 5.4 notes. A step that changes another `done` item names it in `Do:`.

## 2. Steps

### 2.1 [ ] Bridge order operations and their client
- Covers: AC-42
- Files: `mt5bridge/bridge.py` (change), `tests/fake_mt5.py` (change), `src/backtester/adapters/mt5/client.py` (change), `tests/test_bridge.py` (change), `tests/test_mt5_client.py` (change)
- Skills: onion-architecture
- Do: D-3, spec 9.1. New bridge operations: `orders {magic}`, `deals {magic, from, to}` (server seconds), `place {symbol, type: limit|stop, side, volume, price, sl, tp, expires, magic, comment}`, `modify {ticket, price, sl, tp, expires}`, `cancel {ticket}`, `stops {ticket, sl, tp}`; `open` takes optional `sl`, `tp`; `close` takes optional `volume` (partial); `positions` adds `price_open`, `sl`, `tp`, `profit`, `swap`, `time`. Every write operation runs `_demo_only` first (AC-42). `Mt5` gains same-named methods with plain symbols and UTC times; their results are dicts: order `{ticket, symbol, type, side, volume, price, sl, tp, expires_utc, magic, comment}`, deal `{ticket, order, position, time_utc, side, entry: "in"|"out", volume, price, commission, swap, profit, reason, magic}`, position `{ticket, symbol, side, volume, price_open, sl, tp, profit, swap, time_utc, magic, comment}`, write ops `{retcode, comment, order}`. `FakeMt5` keeps pending orders and a deal history so later steps can test against it.
- Check: `uv run pytest -q -x --tb=short tests/test_bridge.py tests/test_mt5_client.py`

### 2.2 [ ] Engine that steps one bar at a time, with warm-up
- Covers: AC-10, AC-11, AC-24
- After: —
- Files: `src/backtester/app/engine.py` (change), `src/backtester/domain/market/live_steps.py` (new), `tests/test_engine.py` (change), `tests/test_live_steps.py` (new)
- Skills: onion-architecture, python-testing-patterns
- Do: D-4, D-5, `backtester/main-spec` 4.5.1–4.5.5. `class Engine` in `app/engine.py`: `Engine(strategy, instrument, sizing, costs, seed, make_rng, datasets, elements, *, broker: OrderBroker, rule, daily_close, rules_at)`, `setup()`, `step(step: Step, m1: Sequence[Bar], trade: bool)` (`trade=False`: the strategy's order calls are dropped and nothing is recorded, the broker still gets the M1 bars), `finish(...)`, `result() -> EngineResult`. `OrderBroker` is a `Protocol` in `engine.py` with the simulated `Broker`'s public surface the loop and `_Context` use. `run_engine` keeps its signature plus `trade_from: datetime | None = None` and is a loop over `Engine`. `LiveSteps(tfs, rule)` in `live_steps.py`: `add(m1: list[Bar]) -> list[Step]` gives the steps closed by the newest M1 bar's open time; over the same bars it yields exactly the steps of `steps()` (AC-11). Hypothesis tests here: `LiveSteps` fed in random slices equals `steps()` (AC-11); `Engine` stepped bar by bar on the simulated broker with `trade` false before a start equals `run_engine(trade_from=start)` in orders, fills and trades (AC-24, AC-10).
- Check: `uv run pytest -q -x --tb=short tests/test_engine.py tests/test_live_steps.py`

### 2.3 [ ] Store a running run: growing folder, index mode and status, API rules
- Covers: AC-43, AC-44, AC-45, AC-47
- After: —
- Files: `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/adapters/storage/catalog.py` (change), `src/backtester/adapters/storage/run_index.py` (change), `src/backtester/adapters/storage/run_delete.py` (change), `src/backtester/domain/runs/index.py` (change), `src/backtester/entrypoints/api_runs.py` (change), `src/backtester/entrypoints/api_configs.py` (change), `src/backtester/entrypoints/cli_runs.py` (change), `tests/test_run_files.py` (change), `tests/test_run_index.py` (change), `tests/test_catalog.py` (change), `tests/test_api_delete.py` (change), `tests/test_api_lists.py` (change), `tests/test_api_summary.py` (change), `tests/test_bt_runs.py` (change)
- Skills: onion-architecture
- Do: D-1, `B4-api` D-3, spec 6.11. A live record is a backtest record plus `mode` (`live`|`signal`), `status` (`running`|`stopped`|`failed`) and `live: {warmup_from, started_utc, ended_utc, ended, error, magic}`; its `period.from`/`period.to` are the start day and the last stored bar's day. `LiveRunFiles(root)` in `run_files.py`: `create(run_id, record)`, `update(run_id, *, record, metrics, trades, bars, elements, orders, signals, equity, log)` (each file through a temp file and `os.replace`), `seal(run_id, record)`; after `seal` any write raises. Index: `runs` gains `mode` and `status` (migrated old rows: `backtest`, `done`); `IndexRow` gains them from the record (`run_mode`, `run_status`); list filters, summary and run reads use them (AC-43, AC-44); tier counts and `with_records` reuse count only `backtest` (AC-45). Run and config DELETE answer 409 naming the running run IDs (AC-47); changes `B6-open-access`'s config-delete criterion if that spec is `done` by then (5.4 note). `bt runs reindex` reads `mode` and `status` from the folder (D-1).
- Check: `uv run pytest -q -x --tb=short tests/test_run_files.py tests/test_run_index.py tests/test_catalog.py tests/test_api_delete.py tests/test_api_lists.py tests/test_api_summary.py tests/test_bt_runs.py`

### 2.4 [ ] Live broker on MT5
- Covers: AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-21, AC-22, AC-25, AC-26, AC-27
- After: 2.1, 2.2, 2.3
- Files: `src/backtester/app/live_broker.py` (new), `src/backtester/app/ports.py` (change), `tests/fakes.py` (change), `tests/test_live_broker.py` (new), `tests/test_live_broker_mt5.py` (new)
- Skills: onion-architecture
- Do: D-3, D-6, spec 6.4, 6.5, 6.10. `OrderTerminal` port in `app/ports.py`, satisfied by `Mt5` from 2.1: `account()`, `positions(magic)`, `orders(magic)`, `deals(magic, start, end)`, `open`, `place`, `modify`, `cancel`, `stops`, `close(ticket, volume)`. `LiveBroker(terminal, instrument, magic, run_id, account: AccountSettings)` satisfies `OrderBroker` (2.2); it checks orders as the simulated broker does before MT5 (6.5), keeps the strategy's one net position over the run's MT5 positions, records `OrderEvent`s and `Trade`s from MT5's answers and deals (AC-20, AC-21), and adds `sync(now)` (reads the run's orders, positions and deals, records fills and closes MT5 made, 6.4) and `close_out(keep_positions: bool) -> list[Left]` for 2.6. Unit tests on an in-memory `FakeOrderTerminal` (a hedging account in `tests/fakes.py`); `test_live_broker_mt5.py` runs the same broker through `fakes.run_mt5` on the bridge, no socket.
- Check: `uv run pytest -q -x --tb=short tests/test_live_broker.py tests/test_live_broker_mt5.py`

### 2.5 [ ] Live run use case: start checks, warm-up, steps, both modes, failures
- Covers: AC-3, AC-4, AC-5, AC-6, AC-7, AC-12, AC-13, AC-23, AC-40, AC-41, AC-46, AC-48
- Files: `src/backtester/app/live.py` (new), `src/backtester/app/backtest.py` (change), `tests/fakes.py` (change), `tests/test_live_run.py` (new)
- Skills: onion-architecture
- Do: D-2, D-4, D-5, D-6, D-7, spec 6.1, 6.2, 7.2. `check_start(request, terminal, catalog, profiles) -> None` raises `LiveRefused` with the message of AC-3–AC-6, and never refuses a signal run for trade or margin mode (AC-7). `run_live(state, *, ports…, now, sleep, stop_requested)` reuses `run_backtest`'s preparation (profile, datasets, specs, cached and current months), factored out of `backtest.py` without changing its results; warms up with `Engine` and `trade=False` (2.2), then each poll reads the newest M1 bars, feeds `LiveSteps`, steps with `trade=True` and sends that step's orders in the same turn (AC-12; poll under 5 s), writes the folder through a `LiveRunStore` port (adapter `LiveRunFiles`, 2.3) and the index row, and stores `live_run.status` events through an `EventSink` port. Live mode uses `LiveBroker` (2.4) and reads the account before each order turn (AC-41); signal mode uses the simulated `Broker` and no `OrderTerminal` write (AC-23). A strategy error ends `failed` after `close_out(False)` (AC-40). Fakes for the two ports go in `tests/fakes.py`; tests drive a fake clock.
- Check: `uv run pytest -q -x --tb=short tests/test_live_run.py tests/test_run_backtest.py tests/test_golden.py`

### 2.6 [ ] Stop and resume
- Covers: AC-28, AC-29, AC-30, AC-32, AC-33, AC-36, AC-37, AC-38, AC-39, AC-52, AC-54
- Files: `src/backtester/app/live.py` (change), `tests/fakes.py` (change), `tests/test_live_stop.py` (new), `tests/test_live_resume.py` (new)
- Skills: onion-architecture
- Do: D-5, D-7, D-9, D-11, spec 6.3, 6.6–6.10, 6.12, 6.13. `stop_requested()` gives `StopRequest(keep_positions)` or None; a stop cancels pending orders and closes or leaves positions through `LiveBroker.close_out` with a 60 s deadline (AC-32), records what it left, seals the folder (AC-33). `resume_live(state, …)` replays from the warm-up start: a live run with `trade=False` throughout, then `LiveBroker.sync` adopts and records what MT5 did while down (AC-37, 6.10); a signal run with `trade=True` up to its last stored step and `trade=False` for the missed steps, so its simulated broker fills its own position and orders on the missed bars (AC-52, D-11). A pending stop request is carried out before any step acts (AC-54); a changed strategy type version ends `failed` (AC-39); bridge errors keep the run `running` and retry (AC-38).
- Check: `uv run pytest -q -x --tb=short tests/test_live_stop.py tests/test_live_resume.py tests/test_live_run.py`

### 2.7 [ ] Live run state and the `live` service
- Covers: AC-35, AC-49
- Files: `src/backtester/adapters/storage/live_runs.py` (new), `src/backtester/adapters/storage/catalog.py` (change), `src/backtester/entrypoints/live.py` (new), `src/backtester/entrypoints/api_events.py` (change), `contract/v1.json` (change), `web/openapi.json` (change), `web/src/api/schema.ts` (change), `tests/test_live_store.py` (new), `tests/test_live_service.py` (new), `tests/test_catalog.py` (change), `tests/test_run_index.py` (change), `tests/test_contract.py` (change)
- Skills: onion-architecture, deploy-ops
- Do: D-2, spec 7.3, 7.4. `SqliteLiveRuns` in `live_runs.py` over a new `live_runs` table (run ID, magic from an autoincrement counter, mode, status `starting|running|stopped|failed|abandoned`, config, requester, warm-up start, start time, claimed time, stop request with `keep_positions`, stop taken time) plus `events` inserts; `claim(run_id)` and `abandon(run_id)` are conditional updates, so an abandoned run is never claimed (AC-8, AC-53 in 2.8). `python -m backtester.entrypoints.live`: on start, one child process per `running` run (`resume_live`) and per `starting` run it claims (`run_live`); restarts a child that dies; heartbeat; `--health` exits 0 while it is under 60 s old; one JSON log line per run start, resume, order sent, MT5 answer and end (7.4). It takes no memory hold (AC-49). `api_events.py` declares the `live_run.status` webhook and type text (AC-48); `contract --write`, `python -m backtester.entrypoints.openapi > web/openapi.json` and `npm run gen:api` in `web/` refresh the contract files.
- Check: `uv run pytest -q -x --tb=short tests/test_live_store.py tests/test_live_service.py tests/test_catalog.py tests/test_run_index.py tests/test_contract.py`

### 2.8 [ ] `bt live` commands and deploy
- Covers: AC-1, AC-2, AC-8, AC-9, AC-31, AC-34, AC-50, AC-51, AC-53
- Files: `src/backtester/entrypoints/cli_live.py` (new), `src/backtester/entrypoints/cli.py` (change), `compose.yaml` (change), `deploy.sh` (change), `status.sh` (change), `tests/test_bt_live.py` (new), `tests/test_mt5_compose.py` (change), `tests/test_ops_scripts.py` (change), `tests/test_deploy_script.py` (change)
- Skills: deploy-ops
- Do: spec 4.1–4.3, 9.2, D-2. `bt live start <config> --mode live|signal [--from]`, `bt live stop <run_id> [--keep-positions]`, `bt live list`: config validated as `bt run` validates it (AC-2), checks through `check_start` (2.5), a `starting` row, then a wait for the claim, `abandon` after 30 s (AC-8); `stop` waits for the stop to be taken, 30 s (AC-53), then for the run's end, 60 s (AC-32); exit codes 0 and 1 as the criteria say. The `live` service in `compose.yaml` on the `backtester-app` image, `restart: unless-stopped`, `init: true`, `stop_grace_period: 30s`, healthcheck `--health`, the volumes and env vars of `worker` that it needs, `depends_on: mt5` healthy without `restart: true`; `deploy.sh` and `status.sh` list it, `status.sh` adds the count of running runs (AC-50).
- Check: `uv run pytest -q -x --tb=short tests/test_bt_live.py tests/test_ops_scripts.py tests/test_deploy_script.py && uv run pytest -q -x --tb=short -m slow tests/test_mt5_compose.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_bt_live.py -k ac_1_`
- AC-2 — `uv run pytest -q tests/test_bt_live.py -k ac_2_`
- AC-3 — `uv run pytest -q tests/test_live_run.py tests/test_bt_live.py -k ac_3_`
- AC-4 — `uv run pytest -q tests/test_live_run.py -k ac_4_`
- AC-5 — `uv run pytest -q tests/test_live_run.py -k ac_5_`
- AC-6 — `uv run pytest -q tests/test_live_run.py -k ac_6_`
- AC-7 — `uv run pytest -q tests/test_live_run.py -k ac_7_`
- AC-8 — `uv run pytest -q tests/test_bt_live.py tests/test_live_store.py -k ac_8_`
- AC-9 — `uv run pytest -q tests/test_bt_live.py -k ac_9_`
- AC-10 — `uv run pytest -q tests/test_engine.py tests/test_live_run.py -k ac_10_`
- AC-11 — `uv run pytest -q tests/test_live_steps.py -k ac_11_`
- AC-12 — `uv run pytest -q tests/test_live_run.py -k ac_12_`
- AC-13 — `uv run pytest -q tests/test_live_run.py -k ac_13_`
- AC-14 — `uv run pytest -q tests/test_live_broker.py tests/test_live_broker_mt5.py -k ac_14_`
- AC-15 — `uv run pytest -q tests/test_live_broker.py -k ac_15_`
- AC-16 — `uv run pytest -q tests/test_live_broker.py -k ac_16_`
- AC-17 — `uv run pytest -q tests/test_live_broker.py -k ac_17_`
- AC-18 — `uv run pytest -q tests/test_live_broker.py -k ac_18_`
- AC-19 — `uv run pytest -q tests/test_live_broker.py -k ac_19_`
- AC-20 — `uv run pytest -q tests/test_live_broker.py -k ac_20_`
- AC-21 — `uv run pytest -q tests/test_live_broker.py -k ac_21_`
- AC-22 — `uv run pytest -q tests/test_live_broker.py -k ac_22_`
- AC-23 — `uv run pytest -q tests/test_live_run.py -k ac_23_`
- AC-24 — `uv run pytest -q tests/test_engine.py -k ac_24_`
- AC-25 — `uv run pytest -q tests/test_live_broker.py tests/test_live_broker_mt5.py -k ac_25_`
- AC-26 — `uv run pytest -q tests/test_live_broker.py -k ac_26_`
- AC-27 — `uv run pytest -q tests/test_live_broker.py -k ac_27_`
- AC-28 — `uv run pytest -q tests/test_live_stop.py -k ac_28_`
- AC-29 — `uv run pytest -q tests/test_live_stop.py -k ac_29_`
- AC-30 — `uv run pytest -q tests/test_live_stop.py -k ac_30_`
- AC-31 — `uv run pytest -q tests/test_bt_live.py -k ac_31_`
- AC-32 — `uv run pytest -q tests/test_live_stop.py -k ac_32_`
- AC-33 — `uv run pytest -q tests/test_live_stop.py tests/test_run_files.py -k ac_33_`
- AC-34 — `uv run pytest -q tests/test_bt_live.py -k ac_34_`
- AC-35 — `uv run pytest -q tests/test_live_service.py -k ac_35_`
- AC-36 — `uv run pytest -q tests/test_live_resume.py -k ac_36_`
- AC-37 — `uv run pytest -q tests/test_live_resume.py -k ac_37_`
- AC-38 — `uv run pytest -q tests/test_live_resume.py -k ac_38_`
- AC-39 — `uv run pytest -q tests/test_live_resume.py -k ac_39_`
- AC-40 — `uv run pytest -q tests/test_live_run.py -k ac_40_`
- AC-41 — `uv run pytest -q tests/test_live_run.py -k ac_41_`
- AC-42 — `uv run pytest -q tests/test_bridge.py -k ac_42_`
- AC-43 — `uv run pytest -q tests/test_api_lists.py tests/test_api_summary.py -k ac_43_`
- AC-44 — `uv run pytest -q tests/test_api_summary.py -k ac_44_`
- AC-45 — `uv run pytest -q tests/test_api_lists.py tests/test_run_index.py -k ac_45_`
- AC-46 — `uv run pytest -q tests/test_live_run.py -k ac_46_`
- AC-47 — `uv run pytest -q tests/test_api_delete.py -k ac_47_`
- AC-48 — `uv run pytest -q tests/test_live_run.py tests/test_contract.py -k ac_48_`
- AC-49 — `uv run pytest -q tests/test_live_service.py -k ac_49_`
- AC-50 — `uv run pytest -q tests/test_ops_scripts.py tests/test_deploy_script.py -k ac_50_`
- AC-51 — On the server only: after `./deploy.sh server`, start `strategies/sample_ma_cross/eurusd_m1.json` live while EURUSD trades, see an MT5 order whose comment holds the run ID within 1 h, deploy again and see the run `running` with no order for a step closed while down, then `bt live stop` and see no MT5 order or position left; also time one month's `bars` call in the `live` log (answer 6).
- AC-52 — `uv run pytest -q tests/test_live_resume.py -k ac_52_`
- AC-53 — `uv run pytest -q tests/test_bt_live.py -k ac_53_`
- AC-54 — `uv run pytest -q tests/test_live_resume.py -k ac_54_`

## 4. Open findings

_None._
