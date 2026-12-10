# Plan: B1 Run store: full metrics, complete run record and rerun, run index, tiers, backups

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-run-store` · Workflow: single-agent · Chunks: 2.1 | 2.2–2.3 | 2.4–2.6 | 2.7 | 2.8

## 1. Constraints

- 1.1 Onion layers: `domain/runs/` and `domain/metrics/` stay pure (no file, SQLite, env, clock or subprocess); SQLite, Parquet, `restic` and `docker` calls live in `adapters/` and `entrypoints/`; wiring only in `entrypoints/` — skill `onion-architecture`, ARCH-4.1–4.3
- 1.2 Run folders are the source of truth; the `runs` table is derived from them and rebuilt by `bt runs reindex`; nothing deletes a run folder — D-1, AC-51
- 1.3 `ENGINE_VERSION` becomes `"4"`: the metrics change alters the golden result, which is stored per engine version, so step 2.1 writes `tests/golden/sample_ma_cross/v1/engine-4/` and keeps `engine-3` (founder, 2026-12-10) — `tests/test_golden.py:99`, `backtester/INSIGHTS.md` 2026-12-09 golden entry
- 1.4 Every SQL value is a bound parameter; a run ID passes `is_run_id` before any path is built; text read from `record.json` is printed through `clean` — spec 9.1, 9.2
- 1.5 `record_sha256` uses the one canonical JSON the run already hashes with (`json.dumps(sort_keys=True, separators=(",", ":"))`, today `_sha256_json` in `app/backtest.py`), moved to `domain/runs/record.py` and used for both — AC-13
- 1.6 Times shown to people: `bt` through `display_zone` and `format_time` (`BT_TIMEZONE`), `status.sh` through `local_time` in `deploy/lib.sh` — ARCH-7.6
- 1.7 Exit codes: 2 with the spec's text for AC-15, AC-25, AC-26, AC-33, AC-39, AC-46; 1 for AC-27 and AC-52; argparse's own errors stay 2
- 1.8 The `runs` table goes into `adapters/storage/catalog.py` `SCHEMA` with `CREATE TABLE IF NOT EXISTS`, `SCHEMA_VERSION` 3; migrations are forward-only — skill `deploy-ops` 6.1
- 1.9 The API keeps its fields: `RecordOut` and `MetricsOut` stay as they are and ignore the new keys — AC-40, `backtester/INSIGHTS.md` 2026-12-09 `RecordOut` entry
- 1.10 The `backup` service follows D-10: app image, `restic` copied from `restic/restic` pinned by tag and digest, uid 10001 (a root process would create a root-owned `-shm` or `-wal` next to the database and lock `api`, `refdata` and `bt` out of it), `db` read-write, `runs`, `datasets` and `price-cache` read-only at the app's paths, `BACKUP_DIR` bind-mounted, compose profile `backup` on only when the target file sets `BACKUP_DIR`, `RESTIC_PASSWORD` only in `deploy/targets/*.env` with a placeholder in `*.env.example` — D-10, 7.4
- 1.11 Ops scripts: `bash` with `set -euo pipefail`, read the target through `deploy/lib.sh`, print each command before it runs, never print a secret or `docker compose config` — skill `deploy-ops` 4.5, 7.4
- 1.12 Script tests use the fake `docker` (`tests/bin/docker`) and job tests a fake `restic` (`tests/bin/restic`); only the real round trip on the local stack is marked `mt5`, as `tests/test_deploy_local.py` is; a test that starts a process or opens a socket is `slow` — skill `onion-architecture` Testing
- 1.13 Not steps: after the review, `implement` applies D-1 to ARCH-2.6 and the ARCH §4 diagram, D-8 to ARCH-6.7 and D-10 to ARCH-6.9, and updates `backtester/README.md` (`bt rerun`, `bt runs`, `bt tiers`, `backup.sh`, `restore.sh`, `BACKUP_DIR`, `RESTIC_PASSWORD`, `BT_TIER_N`) — `docs/README.md` 3.5, 5.3

## 2. Steps

### 2.1 [ ] Full metric set and equity curve
- Covers: AC-1, AC-2, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10
- Files: `src/backtester/domain/metrics/metrics.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/backtest.py` (change), `src/backtester/app/ports.py` (change), `src/backtester/adapters/storage/run_files.py` (change), `tests/fakes.py` (change), `tests/test_metrics.py` (change), `tests/test_run_files.py` (change), `tests/test_bt_run.py` (change, only expected metric values), `tests/golden/sample_ma_cross/v1/engine-4/` (new, from `uv run python tests/golden.py write sample_ma_cross`)
- Skills: onion-architecture, python-testing-patterns (the hypothesis property test)
- Do: `metrics(trades, starting_balance, point: float, server_day: Callable[[datetime], date]) -> Metrics` adds `losses`, `gross_profit_usd`, `gross_loss_usd`, `profit_factor`, `expectancy_usd`, `expectancy_points`, `avg_r`, `r_trades`, `max_drawdown_pct`, `max_consecutive_losses`, `worst_day` (`{"day", "usd"}` or None), a win by `usd > 0`; `equity_curve(trades, start_utc, starting_balance) -> list[EquityPoint(time_utc, balance, drawdown_usd)]`; `RunStore.write(..., equity)` writes `equity.parquet` (`time` timestamp ms UTC, `balance`, `drawdown_usd` float64); `run_backtest` passes `instrument.point` and the profile's server day. Hand-calculated cases per criterion, plus a hypothesis property test: `gross_profit_usd − gross_loss_usd` equals `net_usd` within rounding, `wins + losses <= trades`, the last balance equals `final_balance`, every `drawdown_usd >= 0`. `ENGINE_VERSION = "4"`.
- Check: `uv run pytest -q -x --tb=short tests/test_metrics.py tests/test_run_files.py tests/test_golden.py`

### 2.2 [ ] Strategy name, requester and record hash; full summary
- Covers: AC-11, AC-12, AC-13, AC-14, AC-15, AC-40
- Files: `src/backtester/domain/runs/__init__.py` (new), `src/backtester/domain/runs/record.py` (new), `src/backtester/app/backtest.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/test_run_record.py` (new), `tests/test_bt_run.py` (change), `tests/test_api_runs.py` (change)
- Skills: onion-architecture
- Do: `record.py`: `sha256_json(obj) -> str`, `HASH_EXCLUDED = ("run_id", "created_utc", "requester", "app_version", "rerun_of", "record_sha256")`, `record_sha256(record: dict) -> str`. `RunRequest` gains `name: str = ""`, `requester: str = "admin"`, `rerun_of: str | None = None`; the record gains `strategy.name`, `requester`, `rerun_of` (only when set) and `record_sha256`. `bt run --requester`, checked against `^[a-z0-9_-]{1,64}$` before the config is read; a `UsageError(SettingsError)` maps to exit 2. Summary lines replace the trades, net and drawdown lines (null shows `-`): `trades: <n>, wins <w>, losses <l>, win rate <41.67 %>` · `net: <p> points, <u> USD; gross profit <u> USD, gross loss <u> USD` · `profit factor: <x.xx>; expectancy: <u> USD, <p> points per trade` · `average R: <x.xx> over <n> trades` · `max drawdown: <p> points, <u> USD, <x.xx> %` · `max consecutive losses: <n>` · `worst day: <YYYY-MM-DD> <u> USD`. AC-40: a run written with the new keys answers `GET /api/v1/runs/{id}` with the same field set as a run stored before.
- Check: `uv run pytest -q -x --tb=short tests/test_run_record.py tests/test_bt_run.py tests/test_api_runs.py`

### 2.3 [ ] Pinned month and dataset versions; reproducibility invariant
- Covers: AC-19, AC-20, AC-23, AC-24
- Files: `src/backtester/domain/runs/record.py` (change), `src/backtester/app/ports.py` (change), `src/backtester/adapters/storage/price_cache.py` (change), `src/backtester/app/market_data.py` (change), `src/backtester/app/backtest.py` (change), `tests/fakes.py` (change), `tests/test_price_cache.py` (change), `tests/test_run_pins.py` (new)
- Skills: onion-architecture
- Do: `PriceCache.version(profile_id, symbol, month, version) -> StoredMonth | None`. `Pins(profile_id, symbol, months: Mapping[str, tuple[int, str]], datasets: Mapping[str, tuple[str, int, str]])` and `pins_from_record(record) -> Pins` from `broker_profile.id`, `instrument.symbol`, the `data_snapshot.months` entries with `stored` true and a version, and `datasets` (name → profile, version, `rows_sha256`); a missing key gives empty maps (6.16). `RunRequest.pins: Pins | None = None`. A month pin applies only when the run's profile and symbol match (6.14), a dataset pin only when its scope matches; listed datasets, `instrument_specs` and `trading_calendar` all honour it. A missing version or another hash prints `warning: <symbol> <month> v<n> missing` / `changed` or `warning: dataset <name> v<n> missing` / `changed` through `progress`, then reads as `bt run` does. Invariant test: a run on fakes, then newer month and dataset versions added, then `run_backtest` with `pins_from_record` of the first record gives equal trades, orders, signals, elements, equity, metrics, quality and `record_sha256`.
- Check: `uv run pytest -q -x --tb=short tests/test_price_cache.py tests/test_run_pins.py`

### 2.4 [ ] `bt rerun`
- Covers: AC-16, AC-17, AC-18, AC-21, AC-22, AC-23, AC-25, AC-26, AC-27
- Files: `src/backtester/domain/runs/record.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/test_rerun.py` (new), `tests/test_bt_rerun.py` (new)
- Skills: onion-architecture
- Do: `apply_sets(config: dict, sets: list[str]) -> dict` (value as JSON, else a JSON string) raising `SetError` with `--set must be <field>=<value>` or `--set <field>: no such field in the config of <run_id>`; `version_changes(record, current) -> list[str]`, lines `warning: <what> <stored>, now <current>` with `<what>` one of `engine version`, `strategy type version`, `fill model version`, `app_version`, and `none` for a version the record lacks. `bt rerun <run_id> [--set …] [--from] [--to] [--seed] [--requester] [--accept-short-history]`: `no run <run_id>` (exit 2) unless `is_run_id` and the folder exists; config through `parse_config`, failing with `run <run_id> config: <field>: <message>` or `run <run_id> config: unknown strategy type: <type>` (exit 1); period and seed from the record unless given; name from `strategy.name` (empty when absent); `pins_from_record`; `rerun_of`; the summary gains `rerun of: <run_id>` after `run:`. `bt run` and `bt rerun` share one run-and-print path. CLI test of AC-23: `bt run`, then `bt rerun` on the same account gives equal files and `record_sha256`.
- Check: `uv run pytest -q -x --tb=short tests/test_rerun.py tests/test_bt_rerun.py`

### 2.5 [ ] Run index, `bt runs` and `bt runs reindex`
- Covers: AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-34, AC-35, AC-51, AC-53, AC-54, AC-55
- Files: `src/backtester/domain/runs/index.py` (new), `src/backtester/adapters/storage/catalog.py` (change), `src/backtester/adapters/storage/run_index.py` (new), `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/entrypoints/cli.py` (change), `src/backtester/entrypoints/cli_runs.py` (new), `tests/test_run_index.py` (new), `tests/test_bt_runs.py` (new)
- Skills: onion-architecture
- Do: `IndexRow(run_id, created_utc, type, name, symbol, timeframe, first_day, last_day, requester, record_sha256, trades, net_usd)`; `index_row(run_id, record, metrics) -> IndexRow` (requester `admin` and name `""` when absent, `record_sha256` always computed per AC-13) raising `NotIndexable(reason)` that names the missing key. Table `runs` (`run_id` primary key; indexes on `type, name`, `symbol`, `requester`, `created_utc`). `SqliteRunIndex(path)`: `add(row)`, `ids() -> set[str]`, `drop(ids)`, `find(type, name, symbol, requester, from_day, to_day, limit) -> list[IndexRow]` newest first, overlap on broker days. `RunReader.ids()` lists folder names that pass `is_run_id` (never `.partial`). `bt run`/`bt rerun` add the row after the rename; an `sqlite3.Error` or `OSError` prints AC-29's text and exits 0. Line: `<run_id>  <created, BT_TIMEZONE, with offset>  <type>/<name or ->  <symbol> <tf>  <from>..<to>  <requester>  trades <n>  net <u> USD  <link>`. Tests: `find` over 10,000 rows within 1 s (7.1); the `bt` parser has no command and the API no route that deletes a run (AC-51).
- Check: `uv run pytest -q -x --tb=short tests/test_run_index.py tests/test_bt_runs.py`

### 2.6 [ ] `bt tiers`
- Covers: AC-36, AC-37, AC-38, AC-39, AC-55
- Files: `src/backtester/domain/runs/index.py` (change), `src/backtester/adapters/storage/run_index.py` (change), `src/backtester/entrypoints/cli_runs.py` (change), `tests/test_tiers.py` (new)
- Skills: onion-architecture
- Do: `tier(count: int, n: int) -> Literal["untested", "rare", "popular"]`; `SqliteRunIndex.counts() -> dict[tuple[str, str], int]` of distinct `record_sha256`; configs from `strategies/<type>/<name>.json` under the working directory; `BT_TIER_N` must match `^[1-9][0-9]*$`, default 10. Line: `<type>/<name or ->  runs <n>  <tier>  validated | not validated`, sorted by type and name.
- Check: `uv run pytest -q -x --tb=short tests/test_tiers.py`

### 2.7 [ ] Backup job and the `backup` service
- Covers: AC-41, AC-42, AC-43, AC-47
- Files: `src/backtester/app/backup_schedule.py` (new), `src/backtester/entrypoints/backup.py` (new), `Dockerfile` (change), `compose.yaml` (change), `tests/bin/restic` (new), `tests/test_backup_schedule.py` (new), `tests/test_backup_job.py` (new)
- Skills: onion-architecture, deploy-ops
- Do: `next_backup(after: datetime) -> datetime`: the first 03:00 `Europe/Kyiv` strictly after `after`, in UTC, once a day across both DST changes (hand-calculated: the spring day gives 01:00 UTC, the autumn day 00:00 UTC, the first of its two 03:00s). `python -m backtester.entrypoints.backup` (restic command from `BT_RESTIC`, default `restic`; repository `RESTIC_REPOSITORY=/backup`): opens the repository (`restic cat config`; exit 10 → `restic init`), touches a heartbeat at most 60 s apart while it sleeps, and at each due time copies `/app/data/db/backtester.sqlite3` with `sqlite3.Connection.backup` into `/tmp/backup/db/`, runs `restic backup --json --exclude .partial --exclude '*.tmp' /app/runs /app/data/datasets /app/data/price-cache /tmp/backup/db`, then `restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune`; one JSON line per backup (`time`, `event`, `result`, `snapshot`, `duration_s`, `error`); a failure keeps the loop. Flags: `--once` prints `snapshot <id>, repository <bytes>` (exit 1 and the error on failure), `--status` prints `last <iso-utc> <snapshot> <bytes>` or `none`, `--health` exits 0 while the heartbeat is under 180 s old, `--restore <snapshot|latest> <dir>` runs `restic restore --verify` and `PRAGMA integrity_check` on the restored database and prints both results. Compose `backup` service per 1.10, `restart: unless-stopped`, `init: true`, health check `--health`, no `depends_on` on `mt5`; the bind source falls back to a placeholder path so the file parses with the profile off. `tests/bin/restic` works like `tests/bin/docker`. A compose test checks the profile, restart policy, user, mounts and their read-only flags.
- Check: `uv run pytest -q -x --tb=short tests/test_backup_schedule.py tests/test_backup_job.py`

### 2.8 [ ] `backup.sh`, `restore.sh`, deploy and status
- Covers: AC-44, AC-45, AC-46, AC-48, AC-49, AC-50, AC-52
- Files: `deploy/lib.sh` (change), `backup.sh` (new), `restore.sh` (new), `status.sh` (change), `deploy.sh` (change), `deploy/targets/local.env.example` (change), `deploy/targets/server.env.example` (change), `tests/test_backup_scripts.py` (new), `tests/test_ops_scripts.py` (change), `tests/test_backup_local.py` (new, `mt5`)
- Skills: deploy-ops
- Do: `lib.sh` reads `BACKUP_DIR` (absolute, no space or control character) and exports `COMPOSE_PROFILES=backup` when set. `deploy.sh`: with `BACKUP_DIR`, refuses an empty `RESTIC_PASSWORD` without printing it and creates `BACKUP_DIR` owned by 10001 with a one-off root container before `up`. `backup.sh <target>` runs `dc run --rm --no-deps backup python -m backtester.entrypoints.backup --once` and passes its output and exit code on. `restore.sh <target> <snapshot|latest> <dir>`: `<dir>` absolute; AC-46 refusal when it is under `docker info` `DockerRootDir` or exists and is not empty, checked through `docker run --rm -v /:/host:ro` so nothing is created; then `dc run --rm --no-deps --user 0 -v <dir>:/restore backup … --restore <snap> /restore`. `status.sh` adds `backup` to its services with the profile on, prints AC-48's line from `--status` (time through `local_time`, size through `numfmt --to=iec`), `WARNING backup` when the last snapshot is over 26 h old, missing or unreadable, and `WARNING disk / <n> % used` above 85 % from the `df` line it already reads. `.env.example`: `BACKUP_DIR=` and `RESTIC_PASSWORD=` placeholders. `test_backup_local.py`: a project copy whose local target adds `BACKUP_DIR` and `RESTIC_PASSWORD` under a temp folder, `./deploy.sh local`, a `bt run`, `./backup.sh local`, `./restore.sh local latest <tmp>`, then the restored run folder equals the volume's and `integrity_check` is `ok`.
- Check: `uv run pytest -q -x --tb=short tests/test_backup_scripts.py tests/test_ops_scripts.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_metrics.py tests/test_bt_run.py`
- AC-2 — `uv run pytest -q tests/test_metrics.py`
- AC-3 — `uv run pytest -q tests/test_metrics.py`
- AC-4 — `uv run pytest -q tests/test_metrics.py`
- AC-5 — `uv run pytest -q tests/test_metrics.py`
- AC-6 — `uv run pytest -q tests/test_metrics.py`
- AC-7 — `uv run pytest -q tests/test_metrics.py`
- AC-8 — `uv run pytest -q tests/test_metrics.py`
- AC-9 — `uv run pytest -q tests/test_metrics.py tests/test_run_files.py`
- AC-10 — `uv run pytest -q tests/test_metrics.py`
- AC-11 — `uv run pytest -q tests/test_bt_run.py`
- AC-12 — `uv run pytest -q tests/test_bt_run.py`
- AC-13 — `uv run pytest -q tests/test_run_record.py`
- AC-14 — `uv run pytest -q tests/test_bt_run.py`
- AC-15 — `uv run pytest -q tests/test_bt_run.py`
- AC-16 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-17 — `uv run pytest -q tests/test_rerun.py tests/test_bt_rerun.py`
- AC-18 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-19 — `uv run pytest -q tests/test_run_pins.py`
- AC-20 — `uv run pytest -q tests/test_run_pins.py`
- AC-21 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-22 — `uv run pytest -q tests/test_rerun.py tests/test_bt_rerun.py`
- AC-23 — `uv run pytest -q tests/test_run_pins.py tests/test_bt_rerun.py`
- AC-24 — `uv run pytest -q tests/test_run_pins.py`
- AC-25 — `uv run pytest -q tests/test_rerun.py tests/test_bt_rerun.py`
- AC-26 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-27 — `uv run pytest -q tests/test_bt_rerun.py`
- AC-28 — `uv run pytest -q tests/test_bt_runs.py`
- AC-29 — `uv run pytest -q tests/test_bt_runs.py`
- AC-30 — `uv run pytest -q tests/test_run_index.py tests/test_bt_runs.py`
- AC-31 — `uv run pytest -q tests/test_bt_runs.py`
- AC-32 — `uv run pytest -q tests/test_bt_runs.py`
- AC-33 — `uv run pytest -q tests/test_bt_runs.py`
- AC-34 — `uv run pytest -q tests/test_bt_runs.py`
- AC-35 — `uv run pytest -q tests/test_bt_runs.py`
- AC-36 — `uv run pytest -q tests/test_tiers.py`
- AC-37 — `uv run pytest -q tests/test_tiers.py`
- AC-38 — `uv run pytest -q tests/test_tiers.py`
- AC-39 — `uv run pytest -q tests/test_tiers.py`
- AC-40 — `uv run pytest -q tests/test_api_runs.py`
- AC-41 — `uv run pytest -q tests/test_backup_schedule.py tests/test_backup_job.py`
- AC-42 — `uv run pytest -q tests/test_backup_job.py`
- AC-43 — `uv run pytest -q tests/test_backup_job.py`
- AC-44 — `uv run pytest -q tests/test_backup_scripts.py`
- AC-45 — `uv run pytest -m mt5 -q -x tests/test_backup_local.py` (local stack, real restic); on server the founder runs the restore once by hand at stage end, as the spec requires
- AC-46 — `uv run pytest -q tests/test_backup_scripts.py`
- AC-47 — `uv run pytest -q tests/test_backup_job.py`
- AC-48 — `uv run pytest -q tests/test_ops_scripts.py`
- AC-49 — `uv run pytest -q tests/test_ops_scripts.py`
- AC-50 — `uv run pytest -q tests/test_ops_scripts.py`
- AC-51 — `uv run pytest -q tests/test_bt_runs.py`
- AC-52 — `uv run pytest -q tests/test_backup_scripts.py`
- AC-53 — `uv run pytest -q tests/test_bt_runs.py`
- AC-54 — `uv run pytest -q tests/test_bt_runs.py`
- AC-55 — `uv run pytest -q tests/test_bt_runs.py tests/test_tiers.py`

## 4. Open findings

_None._
