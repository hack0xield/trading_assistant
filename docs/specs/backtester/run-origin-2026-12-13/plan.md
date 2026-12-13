# Plan: run-origin-2026-12-13 Run origin: what a run was edited from, and Save as config moves the run

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `fix/run-origin-2026-12-13` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3–2.4 | 2.5 opus | 2.6

## 1. Constraints

- 1.1 Start only when `fixes-2026-12-13` is merged into `main` (D-7) and the design round of D-6 is approved and committed: the branch starts from that `main`. Step 2.6 builds from `web/DESIGN.md` (run viewer Run details, Save as config dialog) and the pictures `web/design/screens/RunViewer.png`, `RunViewerPhone.png`, `LaunchRerunSave.png`; exact markup and texts in `web/design/canvas/<artboard>.dc.html`. A need the design doesn't cover goes to Known Gaps and the founder, never a new token — skill `ui-design`, D-6
- 1.2 The record's origin, fixed here for every step: `record["origin"] = {"kind": "config" | "defaults", "name": str, "found": bool, "config": dict | None, "set": list[str], "period": {"from": str, "to": str} | None}`. `config` holds the base's resolved values (`config_dict` of the parsed base, `src/backtester/domain/strategy/config.py`); for `defaults`, `type` plus every value the type's schema gives a default, nested as in a config. `set` holds the sorted dotted paths of the leaves the base file itself sets (a leaf: any value but an object, and an empty object; a list is one leaf). `period` is the base file's own period, or None. A base not found (AC-3) is `{"kind": "config", "name": <name>, "found": false, "config": null, "set": [], "period": null}`, and the run viewer treats it as AC-11 says — AC-1, AC-3, D-1
- 1.3 The origin stays out of `record_sha256` (AC-4, D-1) and out of a job's `request_sha256` (`B4-jobs` AC-27): two requests that differ only in their base's content are the same job
- 1.4 The base is read once, at launch: by the API when it accepts the job, by `bt run` and `bt rerun` when they start; configs come from the image's `strategies/` and the saved ones (`B4-launcher` D-1), as `ConfigStore` (`src/backtester/adapters/storage/configs.py`) gives them. A base config that is unreadable or fails its schema at launch counts as not found (AC-3) — AC-2, AC-3, D-2
- 1.5 The v1 contract doesn't change: `contract/v1.json` and `contract/mcp-v1.json` stay as they are, the origin reaches only the answer of `GET /api/v1/runs/{run_id}` and the run viewer, and the save route's new query parameters stay outside the contract — D-5, `B4-launcher` AC-48. New response models get unique class names (`backtester/INSIGHTS.md` 2026-12-12, FastAPI renames clashes); `RecordOut` drops record keys it doesn't list (`backtester/INSIGHTS.md` 2026-12-09)
- 1.6 A rename works as `delete_run` does (`src/backtester/adapters/storage/run_delete.py`): `mode=rw` index connection, `BEGIN IMMEDIATE`, the index row replaced, `record.json` replaced whole from a temp file in the run folder with `os.replace`, then `COMMIT`; on any failure before the commit, rollback and the old `record.json` stays. The save stores the config first, then renames (AC-26, spec 6.15) — D-3, 7.1
- 1.7 Display rules of the origin block and Parameters: keys as dotted paths as Launch rows name them (`web/src/features/launcher/form.ts`), values as Launch rows show them (booleans On/Off, lists and empty objects as JSON text), the type's default in Launch's words (the `{type} default: {value}` text of `fixes-2026-12-13` AC-6); a key absent on one side shows `—` (AC-7). Features never import each other: a helper both need moves to `web/src/lib/` — skill `react-spa`
- 1.8 Tests: pytest with the project's fakes, no `mock.patch` of the project's own modules; a failing write is made by an unwritable run folder or a patched `os.replace` (skill `onion-architecture` Testing). Web: Vitest and Testing Library with fetch stubbed at the API client; a test rendering `routes` ignores top-bar requests (`backtester/INSIGHTS.md` 2026-12-13). Expected values from the spec's examples: `eurusd_a` `params.early_exit` Off → On (4.1, 6.3), `costs.min_spread_points` 4 → 6 (6.2), `margin_zone_e50` defaults with `— → <value>` for `instruments` and `costs.spread_points` (6.4), `risk.mode` `fixed` → `money` (6.7), `test1` (4.2, 6.10, 6.11, 6.14)
- 1.9 Every new text is in English and Russian in `web/src/lib/i18n.tsx` (7.2); `edited` and changed lines are told apart by text, not colour alone (7.3)
- 1.10 `catalog.SCHEMA_VERSION` 6 → 7 adds both new `jobs` columns at once (`origin_json`, `save_as`, migrated as `_add_job_columns` does); it breaks the `user_version` pins in `tests/test_catalog.py` and `tests/test_run_index.py` (`backtester/INSIGHTS.md` 2026-12-13)
- 1.11 Each step names in its `Do:` the items of `done` specs it makes untrue (spec 2.6); whoever changes the code adds the `docs/README.md` 5.4 note, citing this spec's item

## 2. Steps

### 2.1 [ ] Build the origin and the rename in the core
- Covers: —
- Files: `src/backtester/domain/runs/origin.py` (new), `src/backtester/domain/runs/record.py` (change), `tests/test_run_origin.py` (new)
- Skills: onion-architecture
- Do: in `origin.py`, by 1.2: `leaf_paths(data: dict) -> list[str]`; `config_origin(name: str, data: object, types: Mapping[str, type[Strategy]]) -> dict` (raises `ConfigError`/`UnknownType` like `parse_config`); `type_defaults(strategy: type[Strategy]) -> dict`; `defaults_origin(strategy: type[Strategy]) -> dict`; `missing_origin(name: str) -> dict`; `rerun_origin(parent: dict, read: Callable[[str], object | None], types) -> dict`, the AC-2 and AC-3 rule for a rerun from the parent record (`read(name)` gives the base file's JSON or None; empty name → `defaults_origin` of the parent's type; not found or invalid → the parent's origin when it is a found `config` of the same name, else `missing_origin`, 1.4); `renamed_record(record: dict, name: str) -> dict`, a copy with `strategy.name`, `config.period` = the record's `period.from`/`period.to`, `config_sha256` and `record_sha256` recomputed (AC-14, D-3). `HASH_EXCLUDED` gains `origin` (AC-4). Tests: the shapes of 1.2 for `eurusd_a`-like data (two params set → only those paths in `set`), `margin_zone_e50` defaults (no `instruments`, no `costs.spread_points`), each AC-3 branch, `record_sha256` equal with and without `origin`, and `renamed_record` changing only those four fields. Changes `B1-run-store` AC-13 (the hash also leaves out `origin`), by AC-4 (D-1).
- Check: `uv run pytest -q -x --tb=short tests/test_run_origin.py tests/test_run_record.py`

### 2.2 [ ] Record the origin in runs that `bt run` and `bt rerun` store
- Covers: AC-1, AC-2, AC-3, AC-4
- Files: `src/backtester/app/backtest.py`, `src/backtester/entrypoints/cli.py`, `compose.yaml`, `tests/test_run_backtest.py`, `tests/test_rerun.py`, `tests/test_mt5_compose.py` (change)
- Skills: onion-architecture
- Do: `RunRequest.origin: dict | None = None`; `_record` writes `record["origin"]` when it is given (AC-1). `bt run <file>`: `config_origin` of the file, named as `strategy.name` is (AC-2). `bt rerun`: `rerun_origin` of the parent record, reading configs through a `ConfigStore` over `strategies` and `BT_SAVED_STRATEGIES_DIR` (default `data/saved-strategies`, as `entrypoints/backup.py` names it) (AC-2, AC-3, 1.4). `compose.yaml`: the `app` service mounts the `saved-strategies` volume read-only at `/app/data/saved-strategies`, so `bt rerun` on the server finds saved configs. Tests: `test_run_backtest.py`: the stored record holds the request's origin, and a run whose inputs match an indexed run stored without an origin is reused (AC-4, `B4-jobs` AC-29); `test_rerun.py`: a rerun of a named run records that config as read now, of a run with an empty name the type's defaults, of a run whose config is gone the parent's base or `found: false` (AC-3); `test_mt5_compose.py`: the `app` volumes list gains the mount. Changes `B1-run-store` AC-12 (the record also holds `origin`), by AC-1; AC-16 (`bt rerun` reads the base config for the origin; the run is still made from the record), by AC-2.
- Check: `uv run pytest -q -x --tb=short tests/test_run_backtest.py tests/test_rerun.py tests/test_run_origin.py && uv run pytest -q -x --tb=short tests/test_mt5_compose.py -k ac48`

### 2.3 [ ] Record the origin of jobs at submit and pass it to their run
- Covers: AC-1, AC-2, AC-3
- Files: `src/backtester/entrypoints/api_jobs.py`, `src/backtester/domain/jobs/jobs.py`, `src/backtester/adapters/storage/jobs.py`, `src/backtester/adapters/storage/catalog.py`, `src/backtester/entrypoints/job_run.py`, `tests/test_api_jobs.py`, `tests/test_job_store.py`, `tests/test_job_run.py`, `tests/test_catalog.py`, `tests/test_run_index.py` (change)
- Skills: onion-architecture
- Do: `NewJob.origin: dict | None` and `Job.origin: dict | None`, `Job.save_as: str | None` (set in 2.5), stored as `origin_json` and `save_as` (1.10), left out of `request_sha256` (1.3). `submit`: a job from `strategy` takes `config_origin` of the file `_from_file` read, before `overrides` (AC-2); from `config`, `defaults_origin` of its type; from `rerun_of`, `rerun_origin` of the parent record with `store` (1.4). `job_run._request` passes `job.origin` to `RunRequest` (AC-1). Tests: a job of each kind stores its origin; a job from `eurusd_a` with `overrides` keeps `eurusd_a`'s values in its origin; two submits that differ only in the base file's content between them still answer with one job (1.3); the job child's run record holds the job's origin; the schema-7 migration of a schema-6 table.
- Check: `uv run pytest -q -x --tb=short tests/test_api_jobs.py tests/test_job_store.py tests/test_job_run.py tests/test_catalog.py tests/test_run_index.py`

### 2.4 [ ] Serve the origin and the base's state today with the run
- Covers: AC-5, AC-10
- Files: `src/backtester/entrypoints/api_runs.py`, `src/backtester/entrypoints/api.py`, `tests/test_api_runs.py`, `web/openapi.json`, `web/src/api/schema.ts` (change)
- Skills: onion-architecture, react-spa
- Do: `RecordOut.origin: RunOriginOut | None` (1.2's keys; absent for a run stored before, AC-5). `RunOut.base_now: Literal["same", "changed", "gone"] | None`: for a found `config` origin, `gone` when `ConfigStore` has no such config, `changed` when its resolved values today differ from `origin.config` or it no longer parses, else `same`; for `defaults`, `changed` when `type_defaults` of the type differs from `origin.config`; None without a found origin (AC-10, 6.8, 6.9). `runs_router` takes the `ConfigStore` and the types from `create_app`. Regenerate `web/openapi.json` (`uv run python -m backtester.entrypoints.openapi > web/openapi.json`) and `schema.ts` (`npm run gen:api`); `grep '__' web/openapi.json` finds nothing new (1.5).
- Check: `uv run pytest -q -x --tb=short tests/test_api_runs.py tests/test_contract.py tests/test_mcp_contract.py tests/test_openapi_schema.py && cd web && npm run check:api`

### 2.5 [ ] Rename a run on Save as config…, now or when its job ends done
- Covers: AC-14, AC-15, AC-16, AC-17, AC-18, AC-19, AC-20, AC-22, AC-26
- Files: `src/backtester/adapters/storage/run_rename.py` (new), `src/backtester/entrypoints/api_configs.py`, `src/backtester/adapters/storage/jobs.py`, `src/backtester/entrypoints/worker.py`, `src/backtester/entrypoints/api.py`, `compose.yaml`, `tests/test_run_rename.py` (new), `tests/test_api_save_config.py`, `tests/test_worker.py`, `tests/test_bt_runs.py`, `tests/test_api_lists.py`, `tests/test_run_backtest.py` (change)
- Skills: onion-architecture
- Do: `rename_run(runs_root: Path, index_path: Path, run_id: str, name: str) -> bool` (False when no run is stored under the ID), raising `RenameFailed(reason)`, by 1.6 with `renamed_record` and `index_row`. `POST /api/v1/strategies/{type}/{name}` takes optional query `run_id` or `job_id` (not both: 422); a `run_id` that fails `is_run_id` answers 422 before any path is built. After the config is stored: with `run_id`, rename that run (AC-14, AC-19), none when it is gone (AC-20); with `job_id`, `SqliteJobs.set_save_as(job_id, name) -> Job | None` sets `save_as` in one transaction only while the job is `queued` or `running`, else the API renames a `done` job's `run_id` now, and a `failed` or `cancelled` or unknown job renames nothing (AC-17, AC-18); `RenameFailed` → 500 with a `detail` naming the run, the config kept (AC-26). The worker, after `finish` stores `done`, reads the job again and renames its `run_id`, reused or not, to `save_as` when set, logging a failure (AC-17). `compose.yaml`: the `api` comment on `runs` and `db` says they are written to delete or rename a run. Tests: `test_run_rename.py`: record and index row change together, a failing `os.replace` leaves both unchanged (7.1, AC-26), `bt runs reindex` after a rename keeps the new name (AC-16, in `test_bt_runs.py`); `test_api_save_config.py`: AC-14, AC-17–AC-20, AC-26, 6.11, 6.14; `test_worker.py`: a job with `save_as` ending `done`, also reused, gets its run renamed (AC-17); `test_api_lists.py`: after a rename, `GET /api/v1/runs?strategy=` and `GET /api/v1/strategies` count the run under `test1` with tier `rare` and no longer under `eurusd_a` (AC-15); `test_run_backtest.py`: a run of the saved `test1` with the renamed run's inputs is reused, and a rerun of the renamed run carries `test1` (AC-22). Changes `B1-run-store` D-1 (`record.json` changes through a rename), `B2-run-panels` D-5 and `B2-run-viewer` AC-4 (`api` writes runs and the index to rename too), `B4-api` AC-19 (a saved run counts under its new name), `B4-launcher` AC-29 (the save also renames the run), AC-30 (a saved config from a run lists 1 run), by AC-14, AC-15 (D-3, D-4).
- Check: `uv run pytest -q -x --tb=short tests/test_run_rename.py tests/test_api_save_config.py tests/test_worker.py tests/test_bt_runs.py tests/test_api_lists.py tests/test_run_backtest.py`

### 2.6 [ ] Show Edited from and every parameter in Run details; say the run moves in the save dialog
- Covers: AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-13, AC-15, AC-21, AC-23, AC-24, AC-25
- Files: `web/src/features/run-viewer/origin.ts` (new), `web/src/features/run-viewer/origin.test.ts` (new), `web/src/features/run-viewer/RunDetails.tsx`, `web/src/features/run-viewer/RunDetails.test.tsx`, `web/src/components/SaveConfigDialog.tsx`, `web/src/api/queries.ts`, `web/src/features/run-viewer/RunHeader.tsx`, `web/src/features/run-viewer/RunActions.test.tsx`, `web/src/features/jobs/JobPage.tsx`, `web/src/features/jobs/JobPage.test.tsx`, `web/src/lib/i18n.tsx`, `web/e2e/run-panels.spec.ts`, `tests/e2e_app.py` (change)
- Skills: react-spa, ui-design
- Do: by 1.1 and 1.7. `origin.ts`: `changedLines(origin, config, period)` gives the AC-6 lines (top-level `period` left out) with each side's value and whether the base's is the type default (AC-7), and the period line of AC-8; `leafRows(config)` gives AC-13's rows without `period`. `RunDetails`: the origin block before the groups (AC-6–AC-12; `base_now` for AC-10, "Saved as" for AC-12), Parameters one row per leaf with `edited` (AC-13). `SaveConfigDialog` takes an optional `runId` or `jobId`, sends it as the save's query, says the run will be listed under the new name when given (AC-21), and on success invalidates the run, the job, the runs and the strategies queries so the viewer shows the new name and tier without a reload (AC-15); `RunHeader` passes the run, `JobPage` the job while it is `queued` or `running` (AC-17, AC-18). `tests/e2e_app.py`: the panels fixture run gets an origin with a changed key; `run-panels.spec.ts` takes Run details screenshots at 1440×900 and 390×844, light and dark, and of the dialog, for the AC-25 check; then the `web-design-guidelines` review of the changed files. Changes `B2-run-panels` AC-18 (Run details opens with the origin block; Parameters one row per leaf), by AC-6, AC-13.
- Check: `cd web && npm run test -- src/features/run-viewer/origin.test.ts src/features/run-viewer/RunDetails.test.tsx src/features/run-viewer/RunActions.test.tsx src/features/jobs/JobPage.test.tsx && npm run build && npm run e2e -- e2e/run-panels.spec.ts`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_run_origin.py tests/test_run_backtest.py tests/test_job_run.py`
- AC-2 — `uv run pytest -q tests/test_rerun.py tests/test_api_jobs.py`
- AC-3 — `uv run pytest -q tests/test_run_origin.py tests/test_rerun.py`
- AC-4 — `uv run pytest -q tests/test_run_origin.py tests/test_run_backtest.py`
- AC-5 — `uv run pytest -q tests/test_api_runs.py`
- AC-6 — `cd web && npm run test -- src/features/run-viewer/origin.test.ts src/features/run-viewer/RunDetails.test.tsx`
- AC-7 — `cd web && npm run test -- src/features/run-viewer/origin.test.ts src/features/run-viewer/RunDetails.test.tsx`
- AC-8 — `cd web && npm run test -- src/features/run-viewer/origin.test.ts`
- AC-9 — `cd web && npm run test -- src/features/run-viewer/RunDetails.test.tsx`
- AC-10 — `uv run pytest -q tests/test_api_runs.py` | `web/src/features/run-viewer/RunDetails.test.tsx` shows each `base_now` state
- AC-11 — `cd web && npm run test -- src/features/run-viewer/RunDetails.test.tsx`
- AC-12 — `cd web && npm run test -- src/features/run-viewer/RunDetails.test.tsx`
- AC-13 — `cd web && npm run test -- src/features/run-viewer/origin.test.ts src/features/run-viewer/RunDetails.test.tsx`
- AC-14 — `uv run pytest -q tests/test_run_rename.py tests/test_api_save_config.py`
- AC-15 — `uv run pytest -q tests/test_api_lists.py` | `web/src/features/run-viewer/RunActions.test.tsx` shows the new name and tier after the save
- AC-16 — `uv run pytest -q tests/test_bt_runs.py`
- AC-17 — `uv run pytest -q tests/test_api_save_config.py tests/test_worker.py`
- AC-18 — `uv run pytest -q tests/test_api_save_config.py`
- AC-19 — `uv run pytest -q tests/test_api_save_config.py`
- AC-20 — `uv run pytest -q tests/test_api_save_config.py`
- AC-21 — `cd web && npm run test -- src/features/run-viewer/RunActions.test.tsx src/features/jobs/JobPage.test.tsx`
- AC-22 — `uv run pytest -q tests/test_run_backtest.py`
- AC-23 — Met before implementation (D-6): the design round approved by the founder holds the RunViewer, RunViewerPhone and LaunchRerunSave artboards of AC-23; read them in `web/design/screens/`.
- AC-24 — Met before implementation (D-6): read `web/DESIGN.md` (run viewer Run details, Save as config dialog) and `web/design/canvas/`, `web/design/screens/` in the design commit.
- AC-25 — `cd web && npm run build && npm run e2e -- e2e/run-panels.spec.ts` | compare `web/e2e/screenshots/` Run details and dialog shots, light and dark, desktop and phone, with `web/design/screens/` RunViewer, RunViewerPhone, LaunchRerunSave
- AC-26 — `uv run pytest -q tests/test_run_rename.py tests/test_api_save_config.py`

## 4. Open findings

_None._
