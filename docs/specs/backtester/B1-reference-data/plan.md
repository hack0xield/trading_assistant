# Plan: B1 Reference data: datasets, import, as-of reads, instrument specs and trading calendar

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-reference-data` · Workflow: single-agent

## 1. Constraints

- 1.1 Onion layers: definitions, row checks, the canonical rows hash, the as-of view and the calendar rules are pure code in `domain/refdata/`; use cases (`import_rows`, `resolve_datasets`, `snapshot_specs`, `infer_calendar`, the snapshot schedule) in `app/`; CSV and Parquet reading and the version folders in `adapters/storage/`; `bt data` and the `refdata` process in `entrypoints/`. One new port, `DatasetStore`, with `FileDatasetStore` and `FakeDatasetStore` — skill `onion-architecture` rules 1–4, ARCH-4.1–4.3
- 1.2 `domain` and `app` read no clock: the import time, the snapshot time and the schedule's `now` are passed in — `B1-walking-skeleton` AC-33, D-8
- 1.3 Version store, files only (founder, 2026-12-08): `<BT_DATASETS_DIR, default data/datasets>/<name>/<global or profile id>/v<n>/` holding `rows.parquet` and `meta.json` (definition copy, source, `source_sha256`, `rows_sha256`, `rows`, `first_utc`, `last_utc`, `imported_utc`, `profile`). A version is written whole into `<root>/.partial/<random>/`, then `os.rename`d to `v<n>`; the rename fails onto an existing non-empty folder, and the writer retries with `n+1` (AC-15). Nothing is ever rewritten or deleted. No SQLite dataset catalogue: `backtester/main-spec` 4.3 is a proposal `B1-run-store` settles
- 1.4 Definitions are read from `BT_DEFINITIONS_DIR` (default `datasets`, in the image `/app/datasets`); versions live in the `datasets` volume at `/app/data/datasets`
- 1.5 Stored types: `number` float64, `integer` int64, `text` string, `bool` bool, `time` timestamp[us, UTC]. `rows_sha256` is the SHA-256 of one compact JSON array per row in definition column order (times as ISO `Z` with microseconds, floats by `repr`, no value as `null`), so it never depends on Parquet writer bytes (AC-12). The definition's identity for AC-11 is the SHA-256 of its canonical JSON (`sort_keys`, compact)
- 1.6 Each version is read with its stored definition copy, never the current file (AC-48); the current files decide only which datasets exist and what an import is checked against
- 1.7 Times shown with `format_time(…, display_zone())`, stored with `iso_utc` — ARCH-7.6, `B1-walking-skeleton` AC-40
- 1.8 Untrusted text (file values, file and column names, broker strings) is printed only through `clean()`; error output stops at 10 lines plus `… and <n> more`; nothing from a file is run — spec 9.1, 9.2
- 1.9 The account's broker profile is found as `run_backtest._profile` does it (SQLite `mt5_accounts`, else the profile whose `mt5_server` matches, stored), with no bridge request; move that function to `app/datasets.py` or a shared app module and reuse it. Every command that reaches the bridge (`snapshot-specs`, `infer-calendar`, `bt run`'s AC-36 snapshot) checks the terminal's account first — ARCH-3.10, `B1-walking-skeleton` D-3
- 1.10 One terminal: `infer-calendar` reads M1 bars through the price cache, one ended period at a time, never stores an unended or empty period; a snapshot is 1 `account` and 1 `symbols` request — ARCH-3.6, `B1-walking-skeleton` D-7, spec 7.2
- 1.11 Broker day: server-time midnight to midnight, through `ServerTimeRule.to_utc`. The last day is the last broker day that ends by the end of the last ended M1 period. A day gets a break only when the next broker day is inside the range and `open`
- 1.12 A read of an unlisted dataset raises `DatasetNotListed`, whose text the engine prints without a class-name prefix, so `bt run` prints AC-28's line through `StrategyFailed`
- 1.13 `refdata` runs `python -m backtester.entrypoints.refdata` (no new `bt` command); its health check is `python -m backtester.entrypoints.refdata --health`, reading the last success from a SQLite table `specs_snapshots (profile_id, last_success_utc)` that `bt data snapshot-specs` also writes. Compose: `restart: unless-stopped`, `init: true`, exec-form command, `healthcheck`, `depends_on: mt5: {condition: service_healthy, restart: true}`, only `TZ`, `MT5_BRIDGE_URL`, `MT5_LOGIN`, `MT5_SERVER` in `environment:`; JSON log lines to stdout. The process exits non-zero when it can't do its job at all (unusable `MT5_LOGIN`/`MT5_SERVER`, no broker profile, a database it can't open), so the restart policy acts; a bridge failure is retried (AC-39), never an exit. It stops on SIGTERM within `stop_grace_period: 30s`. Health check `start_period` about 60 s with `start_interval: 5s`, since the first snapshot follows `mt5` turning healthy — skill `deploy-ops` 2.1–2.5, 2.8, 4.4
- 1.17 AC-37 drops `instruments` in the same release, unlike `deploy-ops` 6.1 (remove a release later). Accepted: a rollback still works, because the previous release creates the table with `CREATE TABLE IF NOT EXISTS` and refills it from MT5 on its next run (`B1-walking-skeleton` D-4). No backup before the deploy: there is no backup job until B1.30 (`deploy-ops` 6.2)
- 1.18 `.dockerignore` lists what the image may contain, so `datasets/` must be added there; `status.sh` lists its services by name, so `refdata` must be added there — skill `deploy-ops` 7.1, 8.4
- 1.14 Real `deploy/targets/*.env` files are never edited; this spec needs no new target variable — root `CLAUDE.md` Do not touch
- 1.15 Tests: expected values from the spec or by hand. Core tests use the fakes in `tests/fakes.py`, no `mock.patch` of internals; CLI tests call `cli.main([...])` with files in `tmp_path`; bridge tests use `FakeMt5` and the `bridge` fixture, counting ops from `bridge.out` — `backtester/INSIGHTS.md` 2026-12-07
- 1.16 Not steps (`docs/README.md` 8.5): `implement` adds the D-6 exception to ARCH-7.5, the `datasets` volume to ARCH-6.6, the `refdata` service to ARCH-6.9, the broker-change step to `docs/guides/data-sources.md` (D-4), and the `bt data` commands and `BT_DEFINITIONS_DIR`, `BT_DATASETS_DIR` to `backtester/README.md`. It measures 7.1 (1,000,000-row import; a 5-year M1 run with one read per bar against one without) and 7.3 (peak memory of `infer-calendar`) once and puts the numbers in its final report, not in a test

## 2. Steps

### 2.1 [ ] Dataset definitions and row checks
- Covers: AC-1, AC-2, AC-4, AC-12, AC-32, AC-40, AC-47
- Files: `src/backtester/domain/refdata/__init__.py` (new), `src/backtester/domain/refdata/definition.py` (new), `src/backtester/domain/refdata/rows.py` (new), `datasets/instrument_specs.json` (new), `datasets/trading_calendar.json` (new), `tests/test_dataset_definition.py` (new), `tests/test_dataset_rows.py` (new)
- Skills: onion-architecture
- Do: frozen `DatasetDefinition` (`name`, `kind`, `scope`, `description`, `key`, `columns: dict[str, Column]`, `earliest_applies_before=False`; `time_column` is `valid_from` or `time`); `parse_definition(data, file_name) -> DatasetDefinition` raises `DefinitionError(reason)` for AC-1, AC-2 and key columns that are undeclared, optional or `time`. `check_rows(columns: list[str], records: Iterable[Mapping[str, object]], d, source) -> list[Row]` raises `RowErrors(errors: list[RowError(row, column, message)])` with every AC-8 error, values by AC-47 (CSV text or Parquet native); `canonical(rows, d)` sorts by key, then time; `rows_sha256(rows, d)`, `definition_sha256(d)` by 1.5. Test every committed `datasets/*.json` parses (AC-4), and that the two match AC-32 and AC-40 column for column. Hand cases: the same two rows in reverse order, one with `+02:00` and one with `Z`, give one hash; `2024-10-04`, `3.0` as integer, `nan`, `True` as bool are refused.
- Check: `uv run pytest -q -x --tb=short tests/test_dataset_definition.py tests/test_dataset_rows.py`

### 2.2 [ ] Version store and the import use case
- Covers: AC-7, AC-11, AC-13, AC-15, AC-48
- Files: `src/backtester/app/ports.py` (change), `src/backtester/app/datasets.py` (new), `src/backtester/adapters/storage/dataset_files.py` (new), `src/backtester/adapters/storage/dataset_store.py` (new), `tests/fakes.py` (change), `tests/test_dataset_files.py` (new), `tests/test_dataset_store.py` (new), `tests/test_import_dataset.py` (new)
- Skills: onion-architecture, codebase-design
- Do: `read_records(data: bytes, source: str) -> tuple[list[str], Iterator[dict]]` (`PAR1` → Parquet, else UTF-8 CSV with or without BOM). Frozen `VersionInfo(name, scope, number, definition, source, source_sha256, rows_sha256, rows, first_utc, last_utc, imported_utc)` in `app/ports.py`; `DatasetStore` with four methods: `versions(name, scope) -> list[VersionInfo]` (newest first; the latest and a pinned version are looked up in it), `scopes(name) -> list[str]`, `rows(info) -> list[Row]`, `add(info_without_number, rows) -> VersionInfo`. `FileDatasetStore(root)` by 1.3; `FakeDatasetStore`. `import_rows(d, rows, source, source_sha256, scope, now, store) -> ImportOutcome(info, unchanged: bool)` by AC-11 and 1.6. Test AC-15 with two stores on one root adding at once from two threads: numbers 1 and 2, both read back whole; test AC-48 by editing the definition file after a version is stored.
- Check: `uv run pytest -q -x --tb=short tests/test_dataset_files.py tests/test_dataset_store.py tests/test_import_dataset.py`

### 2.3 [ ] `bt data import` and `bt data list`
- Covers: AC-3, AC-5, AC-6, AC-8, AC-9, AC-10, AC-14, AC-16, AC-17, AC-18, AC-19, AC-20
- Files: `src/backtester/entrypoints/cli.py` (change), `src/backtester/entrypoints/cli_data.py` (new), `tests/test_bt_data.py` (new)
- Skills: onion-architecture
- Do: the `data` group in `cli._parser` and `main`, handled in `cli_data.py`; every `bt data` command loads all definitions first (AC-3). `read_capped(stream, limit=200_000_000) -> bytes` keeps nothing past the limit and counts to the end, raising `TooLarge(size)`; text `ceil(size / 100_000) / 10` with one decimal (200,000,001 bytes → `200.1 MB`). Scope by 1.9 and `--profile` (AC-16, AC-17). Lines exactly as AC-5, AC-8, AC-9, AC-11, AC-18, AC-19, with times by 1.7. AC-14: the `data` subcommands are a subset of `import`, `list`, `snapshot-specs`, `infer-calendar`, and no `bt` command opens a version for writing. Tests feed stdin as bytes, including a Parquet file, and use a test definition in `tmp_path` through `BT_DEFINITIONS_DIR`.
- Check: `uv run pytest -q -x --tb=short tests/test_bt_data.py`

### 2.4 [ ] As-of reads in the engine
- Covers: AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-49
- Files: `src/backtester/domain/refdata/asof.py` (new), `src/backtester/domain/strategy/base.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/backtest.py` (change), `tests/test_asof.py` (new), `tests/test_engine.py` (change)
- Skills: onion-architecture
- Do: `AsOfDataset(d, rows)` with `row(key: tuple, t) -> Row | None` (bisect over each key's times, O(log n); the AC-25 fallback sets `earliest_used`) and `events(start, end, known) -> list[Row]`; `DatasetNotListed(name)` by 1.12. `Context.dataset(name) -> DatasetView` with `row(*key)` and `events(start, end)` (AC-49); `_Context` reads at the bar's known time, `bar.time_utc + tf.bar`. `run_engine(…, tf, datasets: Mapping[str, AsOfDataset])`; `run_backtest` passes `{}` for now. Hand cases: key A valid from 01-01 and 01-10; a read at 01-05 gives the first, at 01-10 the second; with `earliest_applies_before`, a read at 12-31 of the year before gives the first and sets the flag; an event published after the known time is hidden, one with a later `time` and an earlier `published` is shown, `end` is excluded; an H1 bar opening 10:00 reads at 11:00; AC-27 with a second version holding rows after `t`.
- Check: `uv run pytest -q -x --tb=short tests/test_asof.py tests/test_engine.py tests/test_run_backtest.py`

### 2.5 [ ] Datasets in configs, runs and run records
- Covers: AC-21, AC-22, AC-29, AC-30, AC-31, AC-50
- Files: `src/backtester/domain/strategy/config.py` (change), `src/backtester/app/datasets.py` (change), `src/backtester/app/backtest.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/test_run_config.py` (change), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change)
- Skills: onion-architecture
- Do: `RunConfig.datasets: list[str] = []`, each `^[a-z][a-z0-9_]{0,39}(@[1-9][0-9]*)?$`; a repeated name is a `ConfigError("datasets", "<name> is listed twice")` (AC-50). `resolve_datasets(refs, definitions, store, profile_id) -> list[ResolvedDataset]` raises `RunError` with the AC-22 texts before any terminal call; AC-31 lines go to `progress`. `run_backtest(…, definitions, datasets: DatasetStore)`; the record gets `datasets: [{name, profile, version, rows_sha256, earliest_used}]` sorted by name. `bt run` loads definitions (AC-3) and builds `FileDatasetStore`. Tests check the listed dataset's entry, not the whole list (2.6 adds `instrument_specs`). AC-30: two `bt run`s of one config with a listed dataset give byte-identical `trades.parquet` and `metrics.json`.
- Check: `uv run pytest -q -x --tb=short tests/test_run_config.py tests/test_run_backtest.py tests/test_bt_run.py`

### 2.6 [ ] Instrument specs from MT5
- Covers: AC-33, AC-34, AC-35, AC-36, AC-37, AC-51
- Files: `mt5bridge/bridge.py` (change), `tests/fake_mt5.py` (change), `tests/test_bridge.py` (change), `src/backtester/adapters/mt5/terminal.py` (change), `src/backtester/app/ports.py` (change), `src/backtester/app/specs.py` (new), `src/backtester/app/backtest.py` (change), `src/backtester/adapters/storage/catalog.py` (change), `src/backtester/entrypoints/cli_data.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/fakes.py` (change), `tests/test_catalog.py` (change), `tests/test_snapshot_specs.py` (new), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change), `tests/test_bt_data.py` (change)
- Skills: onion-architecture
- Do: the bridge's `symbols` returns every AC-32 property of a known symbol (`trade_calc_mode` → `calc_mode`, `trade_tick_size` → `tick_size`, `trade_tick_value` → `tick_value`, …), keeping today's fields. `Terminal.specs(symbols) -> list[dict]` replaces `instrument`; an unknown symbol raises `Mt5Error("unknown symbol: <name>")` before anything is stored (AC-51). `snapshot_specs(profile, terminal, store, d, now) -> ImportOutcome`: the previous rows plus one row per changed or new symbol at `valid_from = now`. `SqliteCatalog`: drop `instruments` on open (AC-37), add `specs_snapshots` (1.13) with `last_snapshot(profile_id)` and `snapshot_succeeded(profile_id, utc)`, `SCHEMA_VERSION = 2`; `Catalog` and `FakeCatalog` lose the instrument methods. `bt data snapshot-specs`. `run_backtest` snapshots first when the profile has no row for its symbol (AC-36), takes `Instrument` from the as-of row at the first bar's known time (AC-35), and always records `instrument_specs`.
- Check: `uv run pytest -q -x --tb=short tests/test_bridge.py tests/test_catalog.py tests/test_snapshot_specs.py tests/test_run_backtest.py tests/test_bt_run.py tests/test_bt_data.py`

### 2.7 [ ] Trading calendar from cached M1 bars
- Covers: AC-41, AC-42, AC-43, AC-53
- Files: `src/backtester/domain/refdata/calendar.py` (new), `src/backtester/app/market_data.py` (new), `src/backtester/app/backtest.py` (change), `src/backtester/app/infer_calendar.py` (new), `src/backtester/entrypoints/cli_data.py` (change), `tests/fakes.py` (change), `tests/test_calendar_rules.py` (new), `tests/test_infer_calendar.py` (new), `tests/test_bt_data.py` (change)
- Skills: onion-architecture
- Do: move the per-period cache-or-fetch loop of `run_backtest` into `ended_period_bars(profile_id, symbol, tf, key, cache, terminal, now, progress) -> list[Bar]`; `first_bars(terminal, symbol, start, end) -> list[Bar]` halves the start like `depth.bar_times` (D-12). `CalendarDays(symbol, rule)` with `add(times)` and `rows(last_day)` by AC-42, AC-43 and 1.11. `infer_calendar(profile, terminal, cache, store, d, now, progress) -> ImportOutcome`: per symbol, find the first period by AC-53, then read periods oldest first, one at a time. `bt data infer-calendar`. `FakeTerminal` gets `history_start` and returns nothing for a range that starts before it. Hand cases in server time (`Europe/Athens`): XAUUSD Monday without bars 23:00–01:00 → break 21:00Z–23:00Z in winter; a hole 19:50–20:40 → starts 20:00; two 40-min holes → the earlier; an FX 5-min rollover hole → no break; Friday → no break; Saturday → `closed`; days before the first with 60 bars → `unknown`. The first run finds a first bar in mid-month; a second run with that version makes no request before its first row's period.
- Check: `uv run pytest -q -x --tb=short tests/test_calendar_rules.py tests/test_infer_calendar.py tests/test_bt_data.py tests/test_run_backtest.py`

### 2.8 [ ] The `refdata` service and its deploy
- Covers: AC-38, AC-39, AC-44, AC-45, AC-46, AC-52
- Files: `src/backtester/app/snapshot_schedule.py` (new), `src/backtester/entrypoints/refdata.py` (new), `compose.yaml` (change), `Dockerfile` (change), `.dockerignore` (change), `deploy.sh` (change), `status.sh` (change), `tests/test_snapshot_schedule.py` (new), `tests/test_refdata_service.py` (new), `tests/test_mt5_compose.py` (change), `tests/test_deploy_script.py` (change), `tests/test_ops_scripts.py` (change), `tests/test_deploy_local.py` (change)
- Skills: onion-architecture, deploy-ops
- Do: `next_attempt(now, last_success, last_failure) -> datetime`: at start with no success on the current UTC day, now; else the next 00:30 UTC; after a failure, 15 min later while no success that UTC day. `entrypoints/refdata.py`: the loop over `snapshot_specs` with one JSON log line per attempt (`outcome`: `stored`, `unchanged` or `failed`, with the error); `--health` exits 0 only when the account's profile has a success within 25 h (AC-52). Compose by 1.13: `refdata` mounts `datasets` and `db`; `app` also mounts `datasets`; a `datasets` volume. Dockerfile copies `datasets/` and creates `/app/data/datasets`; `.dockerignore` lets `datasets/` in (1.18). `deploy.sh`: `datasets` in the `-dirty` paths; failure logs for `mt5 api refdata`. `status.sh`: `SERVICES=(mt5 api refdata)`. Tests: `refdata` exits non-zero on an unusable setting and stops on SIGTERM (1.13). `test_deploy_local.py` (marked `mt5`): after `./deploy.sh local`, `./bt.sh local data list` shows an `instrument_specs` version for `metaquotes-demo` (AC-44); a second deploy leaves every `meta.json` and `rows.parquet` byte-identical (AC-45); 200,000,001 bytes through `./bt.sh local data import instrument_specs -` print `file too large: 200.1 MB > 200 MB`, and a Parquet file with a column `zzz` prints `stdin:1: zzz: …` (AC-6).
- Check: `uv run pytest -q -x --tb=short tests/test_snapshot_schedule.py tests/test_refdata_service.py tests/test_mt5_compose.py tests/test_deploy_script.py tests/test_ops_scripts.py && docker build -q -t backtester-app:plan-check . >/dev/null && docker run --rm --entrypoint sh backtester-app:plan-check -c 'test -f /app/datasets/instrument_specs.json && test -d /app/data/datasets'`

## 3. Verification

- AC-1 — `uv run pytest -q -x --tb=short tests/test_dataset_definition.py`
- AC-2 — `uv run pytest -q -x --tb=short tests/test_dataset_definition.py`
- AC-3 — `uv run pytest -q -x --tb=short tests/test_bt_data.py tests/test_bt_run.py`
- AC-4 — `uv run pytest -q -x --tb=short tests/test_dataset_definition.py`
- AC-5 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-6 — `uv run pytest -q -x --tb=short tests/test_bt_data.py && uv run pytest -m mt5 -q -x --tb=short tests/test_deploy_local.py -k ac6`
- AC-7 — `uv run pytest -q -x --tb=short tests/test_dataset_files.py`
- AC-8 — `uv run pytest -q -x --tb=short tests/test_dataset_rows.py tests/test_bt_data.py`
- AC-9 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-10 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-11 — `uv run pytest -q -x --tb=short tests/test_import_dataset.py tests/test_bt_data.py`
- AC-12 — `uv run pytest -q -x --tb=short tests/test_dataset_rows.py tests/test_dataset_store.py`
- AC-13 — `uv run pytest -q -x --tb=short tests/test_dataset_store.py`
- AC-14 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-15 — `uv run pytest -q -x --tb=short tests/test_dataset_store.py`
- AC-16 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-17 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-18 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-19 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-20 — `uv run pytest -q -x --tb=short tests/test_bt_data.py`
- AC-21 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py tests/test_bt_run.py`
- AC-22 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py tests/test_bt_run.py`
- AC-23 — `uv run pytest -q -x --tb=short tests/test_engine.py`
- AC-24 — `uv run pytest -q -x --tb=short tests/test_asof.py`
- AC-25 — `uv run pytest -q -x --tb=short tests/test_asof.py`
- AC-26 — `uv run pytest -q -x --tb=short tests/test_asof.py`
- AC-27 — `uv run pytest -q -x --tb=short tests/test_asof.py`
- AC-28 — `uv run pytest -q -x --tb=short tests/test_engine.py tests/test_bt_run.py`
- AC-29 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py`
- AC-30 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-31 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py`
- AC-32 — `uv run pytest -q -x --tb=short tests/test_dataset_definition.py`
- AC-33 — `uv run pytest -q -x --tb=short tests/test_bridge.py`
- AC-34 — `uv run pytest -q -x --tb=short tests/test_snapshot_specs.py tests/test_bt_data.py`
- AC-35 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py`
- AC-36 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py tests/test_bt_run.py`
- AC-37 — `uv run pytest -q -x --tb=short tests/test_catalog.py`
- AC-38 — `uv run pytest -q -x --tb=short tests/test_snapshot_schedule.py tests/test_refdata_service.py`
- AC-39 — `uv run pytest -q -x --tb=short tests/test_snapshot_schedule.py tests/test_refdata_service.py`
- AC-40 — `uv run pytest -q -x --tb=short tests/test_dataset_definition.py`
- AC-41 — `uv run pytest -q -x --tb=short tests/test_infer_calendar.py`
- AC-42 — `uv run pytest -q -x --tb=short tests/test_calendar_rules.py`
- AC-43 — `uv run pytest -q -x --tb=short tests/test_calendar_rules.py`
- AC-44 — `uv run pytest -m mt5 -q -x --tb=short tests/test_deploy_local.py -k ac44`
- AC-45 — `uv run pytest -m mt5 -q -x --tb=short tests/test_deploy_local.py -k ac45`
- AC-46 — On the server after the merge, by the founder: `./deploy.sh server`, then `./bt.sh server data infer-calendar` exits 0 and `./bt.sh server data list` shows versions of `instrument_specs` and `trading_calendar` for `metaquotes-demo`.
- AC-47 — `uv run pytest -q -x --tb=short tests/test_dataset_rows.py tests/test_dataset_files.py`
- AC-48 — `uv run pytest -q -x --tb=short tests/test_import_dataset.py tests/test_bt_data.py`
- AC-49 — `uv run pytest -q -x --tb=short tests/test_engine.py`
- AC-50 — `uv run pytest -q -x --tb=short tests/test_run_config.py tests/test_bt_run.py`
- AC-51 — `uv run pytest -q -x --tb=short tests/test_snapshot_specs.py tests/test_bt_run.py`
- AC-52 — `uv run pytest -q -x --tb=short tests/test_refdata_service.py tests/test_mt5_compose.py`
- AC-53 — `uv run pytest -q -x --tb=short tests/test_infer_calendar.py`

## 4. Open findings

_None._
