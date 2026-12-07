# Plan: B1 Minimal chart: a run opens from its link with price, trades and lines

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-minimal-chart` · Workflow: single-agent

## 1. Constraints

- 1.1 Onion layers: `record()` and its checks live in the core (`app/engine.py`, the `Context` protocol in `domain/strategy/base.py`); reading run files is an adapter (`adapters/storage/run_files.py`); routes and response models live in `entrypoints/`. The run reader gets no port: it has one implementation — skill `onion-architecture` rule 2
- 1.2 `domain` and `app` read no clock: a recorded value takes the current bar's open time — `B1-walking-skeleton` AC-33, D-8
- 1.3 `bars.parquet` and `elements.parquet` are written into `.partial/<run_id>/` with the other files and renamed with them, so a run folder is always whole — `B1-walking-skeleton` AC-38, `src/backtester/adapters/storage/run_files.py` `RunFiles.write`
- 1.4 Fixed Parquet schemas: bars `time` timestamp[ms, UTC], `open`, `high`, `low`, `close` float64, `tick_volume`, `spread` int64; elements `name` string, `time` timestamp[ms, UTC], `value` float64. Same inputs give the same bytes (AC-6) — `src/backtester/adapters/storage/run_files.py` `TRADES_SCHEMA`
- 1.5 `record()` errors raise `ValueError` inside `on_bar`, so the engine's `StrategyFailed` gives the AC-8 line: `ValueError: record: <name> = <value> is not a finite number` (also for a bool or a non-number) and `ValueError: record: <name> recorded twice on one bar` — `B1-walking-skeleton` AC-8
- 1.6 `WEB_BASE_URL` is checked by compose in the `app` service, `${WEB_BASE_URL:?WEB_BASE_URL is missing or empty}`, like `MT5_LOGIN`, so every ops script refuses a target file without it (founder, 2026-12-07). An empty value is "not set" in `bt run` (AC-8). Real `deploy/targets/*.env` files are never edited: the founder adds the line — root `CLAUDE.md` Do not touch
- 1.7 API errors are `HTTPException` with the spec's text as `detail`. `is_run_id()` (26 characters of the ULID alphabet, upper case) runs before any `Path` is built from the ID (AC-17)
- 1.8 The chart endpoint counts rows from the Parquet metadata before it reads columns (D-6), builds the columns from pyarrow and returns a `JSONResponse`, so no bar array goes through pydantic validation (7.2). It still declares its response model, for the OpenAPI schema. `GZipMiddleware(minimum_size=1024)` on the app (7.1)
- 1.9 UI rules: types only from the generated schema (`web/openapi.json` → `web/src/api/schema.ts`); the chart is created once in an effect and removed on cleanup; bar arrays never go into React state; the UI computes no values; no runtime dependency beyond the stack — skill `react-spa` rules 2, 3, 6, Stack
- 1.10 Chart time: Lightweight Charts gets UTC seconds unchanged; the axis (`timeScale.tickMarkFormatter`) and the crosshair (`localization.timeFormatter`) format them in the browser's zone with `Intl`. Never shift bar times by the local offset: two bars collide when clocks go back and `setData` fails (founder, 2026-12-07) — skill `react-spa` rule 8
- 1.11 Markers: long entry `arrowUp` `belowBar`, short entry `arrowDown` `aboveBar`, exit `circle` `atPriceMiddle` at the trade's exit price (founder, 2026-12-07); markers sorted by time (6.4, 6.5)
- 1.12 TanStack Query `retry: false`, so an error shows at once and Retry refetches only the failed queries (AC-31). The page fetches the run first; chart and trades only when `"chart": true`
- 1.13 Untrusted strings (run ID, broker strings, element names) render only as React text; no `dangerouslySetInnerHTML` — spec 9.1, 9.3
- 1.14 No design yet: shadcn's default light theme, no `DESIGN.md`, no artifact comparison; chart line colours are a short fixed list in `chart/` — spec 3.5, skill `ui-design` Building a screen 2
- 1.15 Tests: expected values from the spec or by hand. Component tests stub `fetch` at the API client; jsdom tests mock the third-party `lightweight-charts` package (no canvas), never a project module; the canvas is checked by Playwright on the built app — skill `react-spa` Testing
- 1.16 `api` mounts `runs` read-only at `/app/runs`; ports stay on `127.0.0.1`. A new volume first mounted read-only still takes the image's `app` owner, so `bt run` can write it afterwards (checked 2026-12-07 with `backtester-app:current`) — `B0-deploy-skeleton` AC-23, spec 7.3
- 1.17 `./check.sh` stays check-only: it runs `npm run check` in `web/` and fails with `run npm ci in web/` when `web/node_modules` is missing — spec 7.5

## 2. Steps

### 2.1 [ ] Record line values from the strategy
- Covers: AC-2, AC-3, AC-5
- Files: `src/backtester/domain/strategy/base.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/domain/strategy/sample_ma_cross.py` (change), `src/backtester/app/backtest.py` (change), `tests/test_engine.py` (change), `tests/test_sample_ma_cross.py` (change), `tests/test_run_backtest.py` (change)
- Skills: onion-architecture
- Do: `Context.record(name: str, value: float) -> None`; frozen `Recorded(name: str, time_utc: datetime, value: float)` in `base.py`; `run_engine` returns `EngineResult(trades: list[Trade], elements: list[Recorded])`; checks by 1.5. `sample_ma_cross` records `SMA <fast>` from bar `fast-1` and `SMA <slow>` from bar `slow-1`; trades unchanged. Hand case: closes 1,2,3,4 with fast 2, slow 3 → `SMA 2` 1.5, 2.5, 3.5 at bars 1–3; `SMA 3` 2.0, 3.0 at bars 2–3. A failing record leaves no run (`FakeRunStore` empty).
- Check: `uv run pytest -q -x --tb=short tests/test_engine.py tests/test_sample_ma_cross.py tests/test_run_backtest.py`

### 2.2 [ ] Store the run's bars and recorded values
- Covers: AC-1, AC-4, AC-6
- Files: `src/backtester/app/ports.py` (change), `src/backtester/app/backtest.py` (change), `src/backtester/adapters/storage/run_files.py` (change), `tests/fakes.py` (change), `tests/test_run_files.py` (change), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change)
- Skills: onion-architecture
- Do: `RunStore.write(run_id, record, metrics, trades, bars: list[Bar], elements: list[Recorded]) -> str`; `bars_table()` and `elements_table()` by 1.4, elements sorted by name, then time. Tests: bars read back from `bars.parquet` give the record's `bars.sha256` (`bars_sha256`); two `bt run` of the same config, period and seed give byte-identical `bars.parquet` and `elements.parquet`.
- Check: `uv run pytest -q -x --tb=short tests/test_run_files.py tests/test_run_backtest.py tests/test_bt_run.py`

### 2.3 [ ] Print the run link
- Covers: AC-7, AC-8, AC-9, AC-10, AC-11
- Files: `src/backtester/entrypoints/cli.py` (change), `compose.yaml` (change), `deploy/targets/local.env.example` (change), `deploy/targets/server.env.example` (change), `tests/test_bt_run.py` (change), `tests/test_mt5_compose.py` (change)
- Skills: onion-architecture, deploy-ops
- Do: read `WEB_BASE_URL` with the other env checks in `_run`, before any bridge request; check by AC-9 (scheme, whitespace, any Unicode `C*` character); after `folder:` print `link: <base without trailing />/runs/<run_id>`, or `WEB_BASE_URL not set; no run link` to stderr. Compose by 1.6; the compose test fixtures' env files get the variable.
- Check: `uv run pytest -q -x --tb=short tests/test_bt_run.py tests/test_mt5_compose.py`

### 2.4 [ ] Serve one run's record, trades and chart data
- Covers: AC-12, AC-13, AC-14, AC-15, AC-16, AC-17, AC-18, AC-19
- Files: `src/backtester/adapters/storage/ulid.py` (change), `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/entrypoints/api_runs.py` (new), `src/backtester/entrypoints/api.py` (change), `compose.yaml` (change), `tests/test_api_runs.py` (new), `tests/test_mt5_compose.py` (change)
- Skills: onion-architecture, react-spa
- Do: `is_run_id(s: str) -> bool`; `RunReader(root)` with `exists`, `record`, `metrics`, `trades`, `has_chart`, `bar_count`, `chart`; `runs_router(reader) -> APIRouter` with pydantic response models `RunOut` (record fields of `B1-walking-skeleton` AC-35, metrics of AC-37, `chart: bool`), `TradesOut`, `ChartOut`; `create_app(runs_dir=…)` defaults to `BT_RUNS_DIR` or `runs`; 1.7, 1.8. Tests: fixture runs written by `RunFiles` in `tmp_path`; a lower-case ID whose folder exists still gives 404; the `api_no_bridge` fixture for AC-18; `Accept-Encoding: gzip` gives `Content-Encoding: gzip` (7.1); one request log line per new endpoint (7.6); a uvicorn subprocess serving a 200,000-bar run stays under 300 MiB `VmHWM` (7.2).
- Check: `uv run pytest -q -x --tb=short tests/test_api_runs.py tests/test_api.py tests/test_mt5_compose.py`

### 2.5 [ ] Scaffold the web UI and serve it from `api`
- Covers: AC-20, AC-21, AC-33
- Files: `web/` (new: `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.json`, `tsconfig.app.json`, `biome.json`, `components.json`, `index.html`, `.gitignore`, `openapi.json`, `src/main.tsx`, `src/routes.tsx`, `src/routes.test.tsx`, `src/index.css`, `src/api/schema.ts`, `src/api/client.ts`, `src/lib/utils.ts`, `src/test/setup.ts`), `src/backtester/entrypoints/openapi.py` (new), `src/backtester/entrypoints/api.py` (change), `check.sh` (change), `tests/test_api_spa.py` (new), `tests/test_openapi_schema.py` (new), `tests/test_check_script.py` (change)
- Skills: react-spa, shadcn
- Do: the `react-spa` stack, versions pinned; `npm run gen:api` (`openapi-typescript openapi.json -o src/api/schema.ts`); `npm run check` also fails on a stale `schema.ts`. `python -m backtester.entrypoints.openapi > web/openapi.json`; a pytest fails when it differs from `create_app().openapi()`. `create_app(web_dist=…)` (`BT_WEB_DIST` or `web/dist`): files from `dist`, `index.html` for other non-`/api/`, non-`/mcp` paths, JSON 404 under `/api/`. `/` and not-found texts of AC-33 in `routes.tsx`; 1.17.
- Check: `uv run pytest -q -x --tb=short tests/test_api_spa.py tests/test_openapi_schema.py tests/test_check_script.py && cd web && npm run check`

### 2.6 [ ] Run page: header and states
- Covers: AC-22, AC-23, AC-27, AC-29, AC-30, AC-31, AC-32
- Files: `web/src/lib/time.ts` (new), `web/src/lib/time.test.ts` (new), `web/src/api/queries.ts` (new), `web/src/components/ui/button.tsx` (new, shadcn CLI), `web/src/features/run-viewer/RunViewer.tsx` (new), `web/src/features/run-viewer/RunHeader.tsx` (new), `web/src/features/run-viewer/RunViewer.test.tsx` (new), `web/src/routes.tsx` (change)
- Skills: react-spa, ui-design, web-design-guidelines
- Do: `browserZone(): string` (`UTC` when `Intl` gives none, 6.7), `formatLocal(utcSeconds: number, zone: string): string` → `YYYY-MM-DD HH:MM ±HH:MM`; `useRun`, `useTrades`, `useChart` by 1.12. Hand case for AC-23: period 2025-03-01 to 2025-06-30 on `MetaQuotes-Demo` (start 2025-02-28T22:00:00Z, end 2025-06-30T21:00:00Z) in `America/New_York` → `2025-03-01 00:00 server – 2025-07-01 00:00 server` and `2025-02-28 17:00 -05:00 – 2025-06-30 17:00 -04:00`. The chart area is a placeholder until 2.7.
- Check: `cd web && npm run test -- src/lib/time.test.ts src/features/run-viewer/RunViewer.test.tsx`

### 2.7 [ ] Chart: candles, trade markers and recorded lines
- Covers: AC-24, AC-25, AC-26, AC-28
- Files: `web/src/chart/series.ts` (new), `web/src/chart/series.test.ts` (new), `web/src/chart/RunChart.tsx` (new), `web/src/lib/time.ts` (change), `web/src/lib/time.test.ts` (change), `web/src/features/run-viewer/RunViewer.tsx` (change), `web/src/features/run-viewer/RunViewer.test.tsx` (change), `web/src/test/setup.ts` (change), `web/playwright.config.ts` (new), `web/e2e/run-viewer.spec.ts` (new), `tests/e2e_app.py` (new)
- Skills: react-spa, lightweight-charts, web-design-guidelines
- Do: pure `candles(chart)`, `lines(chart) -> {name, data}[]`, `markers(trades)` by 1.11; `tickMark(utcSeconds, zone)` and `crosshairTime(utcSeconds, zone)` by 1.10; `RunChart` adds candlesticks, one `LineSeries` per element with `title: name`, `createSeriesMarkers`, and puts the counts it drew on its container (`data-bars`, `data-markers`, `data-lines`). `tests/e2e_app.py` writes a fixture run (with trades, a reversal and an `end_of_run` exit) and one with no trades, then serves `web/dist` with uvicorn; Playwright at 1440×900 checks the canvas, the counts, `No trades in this run.` and no console errors, and saves a screenshot. Browsers: `npx playwright install chromium` once.
- Check: `cd web && npm run test -- src/chart/series.test.ts src/lib/time.test.ts src/features/run-viewer/RunViewer.test.tsx && npm run build && npm run e2e`

### 2.8 [ ] Build the UI into the app image
- Covers: AC-34
- Files: `Dockerfile` (change), `.dockerignore` (change), `deploy.sh` (change), `tests/test_deploy_script.py` (change)
- Skills: deploy-ops, react-spa
- Do: a Node stage (`node:22-slim`, pinned by digest) runs `npm ci && npm run build` in `web/`; the runtime image copies `web/dist` to `/app/web/dist` and has no Node (7.5). `.dockerignore` lets `web/` in without `node_modules`, `dist`, `e2e` output. `deploy.sh` marks the tag `-dirty` when `web` has uncommitted changes. Local proof of AC-34: `./deploy.sh local`, `./bt.sh local run …`, open the printed link.
- Check: `docker build -q -t backtester-app:plan-check . >/dev/null && docker run --rm --entrypoint sh backtester-app:plan-check -c 'test -f /app/web/dist/index.html && ! command -v node' && uv run pytest -q -x --tb=short tests/test_deploy_script.py`

## 3. Verification

- AC-1 — `uv run pytest -q -x --tb=short tests/test_run_files.py tests/test_run_backtest.py`
- AC-2 — `uv run pytest -q -x --tb=short tests/test_engine.py`
- AC-3 — `uv run pytest -q -x --tb=short tests/test_engine.py tests/test_run_backtest.py`
- AC-4 — `uv run pytest -q -x --tb=short tests/test_run_files.py`
- AC-5 — `uv run pytest -q -x --tb=short tests/test_sample_ma_cross.py`
- AC-6 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-7 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-8 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-9 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-10 — `uv run pytest -q -x --tb=short tests/test_mt5_compose.py`
- AC-11 — `grep -Fx 'WEB_BASE_URL=http://localhost:8000' deploy/targets/local.env.example deploy/targets/server.env.example`
- AC-12 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-13 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-14 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-15 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-16 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-17 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-18 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-19 — `uv run pytest -q -x --tb=short tests/test_mt5_compose.py`
- AC-20 — `uv run pytest -q -x --tb=short tests/test_api_spa.py`
- AC-21 — `uv run pytest -q -x --tb=short tests/test_api_spa.py`
- AC-22 — `! (grep -rnE 'fetch\(|EventSource|XMLHttpRequest' web/src --include='*.ts' --include='*.tsx' --exclude='*.test.ts' --exclude='*.test.tsx' | grep -v '^web/src/api/')`
- AC-23 — `cd web && npm run test -- src/lib/time.test.ts src/features/run-viewer/RunViewer.test.tsx`
- AC-24 — `cd web && npm run test -- src/lib/time.test.ts && npm run build && npm run e2e`
- AC-25 — `cd web && npm run test -- src/chart/series.test.ts && npm run build && npm run e2e`
- AC-26 — `cd web && npm run test -- src/chart/series.test.ts && npm run build && npm run e2e`
- AC-27 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx`
- AC-28 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx src/chart/series.test.ts`
- AC-29 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx`
- AC-30 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx`
- AC-31 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx`
- AC-32 — `cd web && npm run test -- src/features/run-viewer/RunViewer.test.tsx`
- AC-33 — `cd web && npm run test -- src/routes.test.tsx`
- AC-34 — On `local`: `./deploy.sh local`, `./bt.sh local run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31`, open the link: candles, markers, `SMA 10` and `SMA 30`, under 2 s (7.1). On the server after the merge, by the founder, once `WEB_BASE_URL` is in both target files: the same through the SSH tunnel.

## 4. Open findings

_None._
