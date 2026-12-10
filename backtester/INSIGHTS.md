# Insights: backtester

Findings about `backtester` only, including its deploy. Findings about both projects, the server host or repo tooling go in `../INSIGHTS.md`.

Rules: the `engineering-insights` skill (`../.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

- **2026-12-06**: WineHQ staging `11.23~trixie-1` in Docker runs `mt5setup.exe /auto` (about 30 s, then the terminal's first run exits by itself) and `terminal64.exe /portable` logs in from `/config:` in about 50 s on a fresh volume, 12 s after a restart or a terminal kill; the image builds in about 2 min. Ref: `mt5bridge/Dockerfile`, `tests/test_mt5_container.py`
- **2026-12-06**: The `mt5` container uses about 370 MiB of memory and 3 % CPU at steady state (11 min healthy, logged in, no charts or EAs). Size the server for that plus Wine's spike at start. Ref: B0-mt5-terminal 7.4, `docker stats --no-stream backtester-mt5`
- **2026-12-06**: `MetaQuotes-Demo` server time is `Europe/Athens` (EET/EEST, EU DST dates), i.e. Kyiv time, not New York + 7. Measured: in the US/EU DST gap week 2026-10-26..30, 08:30 ET releases spike at 14:30 server (15:30 in normal weeks); Friday's last tick 23:59:56 server = NY close. Ref: `brokers/metaquotes-demo.json`
- **2026-12-06**: `MetaQuotes-Demo` daily break follows New York, not server or Kyiv midnight. Normal weeks: FX lacks only the 00:00 server M1 bar on most weekdays (first bar 00:01; EURUSD 2025-10 and 2026-11), XAUUSD breaks 23:00–01:00 server. Gap week 2026-10-26..30 (M1): FX rollover gaps 22:54–23:01 and Friday close 23:00 server; XAUUSD break 23:00–00:00 (CME 18:00 ET reopen). Ref: B0-mt5-bridge AC-29
- **2026-12-06**: `MetaQuotes-Demo` gap-week opens over 2024–2026 (H1, spring has no M1): FX weeks always open Monday 00:00 server; Friday closes at 23:00 server in spring gap weeks (17:00 EDT under EET). Ref: weekly first H1 bars via `bars`
- **2026-12-06**: `MetaQuotes-Demo` broker names are `EURUSD`, `GBPUSD`, `XAUUSD` with no suffix (bridge `symbols`: known); no crypto symbols. The demo account is hedging (`margin_mode` 2 from `account`). Ref: `brokers/metaquotes-demo.json`
- **2026-12-06**: Bridge timings on `local` (spec 7.4): 71,063 EURUSD M1 bars in 0.42 s; 873,727 ticks in 3.25 s (a 1,460,875-tick range is refused in 1.45 s). Ref: `tests/test_mt5_bridge_container.py`
- **2026-12-07**: The terminal closes cleanly on `docker stop backtester-mt5` in about 4 s, exit code 0, via `wine taskkill /im terminal64.exe` (no `/f`), only because `mt5ctl` starts it with `Popen(process_group=0)`: supervisord's `stopasgroup=true` would SIGTERM Wine directly and it dies in 20 ms. Ref: `mt5bridge/mt5ctl.py` `launch`
- **2026-12-07**: `compose up` doesn't recreate a container when only `build:` (args, tags) changes, and a fully cached `compose build` gives the same image ID; so `deploy.sh` keeps `mt5` running even when its `-dirty` tag is rebuilt (unchanged deploy 3.4 s on `local`). Ref: `deploy.sh`, `tests/test_deploy_local.py`
- **2026-12-07**: Server memory right after the first deploy: `api` 90 MiB (budget 300 MiB, spec 7.5), `mt5` 747 MiB at 16 % CPU while the terminal syncs after its first login. Ref: `docker --context server stats --no-stream`
- **2026-12-08**: Serve the SPA from `app.router.default`, not a `/{path:path}` route: a catch-all route full-matches every path, so Starlette's 405 for a known path and its trailing-slash redirect stop working. Wrap `Path.resolve()` in `try/except (ValueError, OSError)`: `GET /%00` raises there (500). Ref: `src/backtester/entrypoints/api.py` `_spa`
- **2026-12-08**: H1, H4 and D1 built from cached M1 (first open, max high, min low, last close, summed tick volume, **min spread**) match `MetaQuotes-Demo`'s own bars exactly, spread included, for EURUSD, GBPUSD and XAUUSD over 2026-11 broker days (B1-market-data AC-5, D-2). Ref: `uv run pytest -m mt5 tests/test_bars_from_m1_mt5.py`
- **2026-12-09**: `sample_ma_cross/eurusd_m1.json` 2021–2025 on `server` (1,861,227 M1 bars, 74,794 trades, M1 cache warm): `bt run` wall 101 s (114 s via `bt.sh` with container start), peak RSS 2.6 GiB on a 3.3 GiB, 2-CPU host. Two such runs at once, or a big run while `mt5` syncs, will run out of memory. Ref: B1-execution AC-59, D-7

## What Doesn't Work

- **2026-12-06**: WineHQ stable 9.0, 10.0 and 11.0 can't run MT5 build 6380: `terminal64.exe` (and on 11.0 also `mt5setup.exe`) stops at "A debugger has been found running in your system". `seccomp=unconfined`, `--privileged` and Windows version win10/win11 don't help. Use staging. Ref: WineHQ bug 57950
- **2026-12-06**: Fetching anything from cmegroup.com doesn't work: `curl` gets `403`, WebFetch times out, and the permission classifier denies more fetch attempts. Ask the founder for a manual download (`docs/guides/data-sources.md` 4.2), and read clearing advisories through WebSearch results. Ref: guide 4.8
- **2026-12-08**: The chart endpoint for 200,000 bars peaked at 285 MiB (budget 300, spec 7.2) as a `JSONResponse` of Python lists; JSON built one Parquet column at a time with `json.dumps` and sent as bytes peaks at 226 MiB. Keep it that way until range loading (B2.4). Ref: `RunReader.chart_json`, `test_api_runs.py`
- **2026-12-09**: Filling an inside-bar stop loss at its level is wrong: an entry filled at the M1 open on the ask can get a stop the bid open already passed (by the spread), so the fill must be the worse of level and open (AC-13). Hand tests missed it; the hypothesis property test found it. Ref: `Broker._exits`, `tests/test_broker.py`

- **2026-12-10**: A host probe through `docker run -v /:/host:ro backtester-app:current` runs as uid 10001, so a path under a 0700 parent looks absent (`[ -e ]` false) and a full folder passed `restore.sh`'s AC-46 check; probe with `--user 0`. Ref: `restore.sh`, `tests/test_backup_local.py`

## Codebase Patterns

- **2026-12-06**: `mt5` container tests may delete the `backtester_mt5-terminal` volume, with `deploy/targets/local.env` only, to prove a fresh start; any other target file is refused. Why: founder's exception to `deploy-ops` 5.2 for AC-1. Ref: `docs/specs/backtester/B0-mt5-terminal/spec.md` AC-1
- **2026-12-07**: `verify-plan.py` on B0-deploy-skeleton and `uv run pytest -m mt5 tests/test_deploy_local.py` redeploy the local stack several times and stop `backtester-mt5` once (AC-33); expect about 1 min per run and a terminal relogin. Ref: `tests/test_deploy_local.py`
- **2026-12-07**: Lightweight Charts gets UTC seconds unchanged; show local time only through `tickMarkFormatter` and `localization.timeFormatter` with `Intl`. Never use the docs' recipe of shifting bar times by the local offset (founder). Why: at a DST fall-back two H1/M1 bars get the same time and `setData` refuses the run. Ref: B1-minimal-chart AC-24, `web/src/lib/time.ts`
- **2026-12-07**: In tests on the `bridge` fixture, count bridge operations from `bridge.out` (one JSON log line per op), not `FakeMt5.count`: the bridge's `bars` op also calls `symbol_info`, so it looks like a second `symbols`. Ref: `tests/test_bt_run.py` `bridge_ops`
- **2026-12-08**: `tests/test_data_sources_guide.py` pins `docs/guides/data-sources.md` to exactly its six `##` sections (B0-data-sources AC-10): add a new topic as a numbered item of a section, or `./check.sh` fails. Ref: guide 6.5
- **2026-12-08**: Synthetic hourly M1 series for `bt run` tests must skip the repeated server hour at the October DST fall-back (Europe/Athens): the bar builder merges both into one H1 bar, so a year gives `365*24 - 1` H1 bars. Ref: `tests/test_run_backtest.py` `SERIES`, B1-market-data 6.3
- **2026-12-09**: Run M1 bars stay in memory as stdlib `array` columns (`'q'` times, `'d'` prices), not `Bar` objects (~500 MB for 5 years) and not numpy (founder, B1-execution planning), though main-spec 4.5.6 says "Arrow or NumPy". Ref: B1-execution D-1
- **2026-12-09**: `GET /api/v1/runs/{id}` serves `record.json` through `RecordOut`, which silently drops keys it doesn't list: a new record key (e.g. `fill_model`) reaches the API and UI only after `RecordOut` changes. Ref: `src/backtester/entrypoints/api_runs.py:77`
- **2026-12-09**: A new `sample_ma_cross` param with a default changes the stored `record.json` params and the type schema, breaking `test_run_config`, `test_bt_run`, `test_run_backtest` and `test_api_strategy_types`: a plan adding a param lists them in `Files`. Ref: B1-execution step 2.6
- **2026-12-09**: The golden test fails on any new `trades.parquet` column or `metrics.json` key, not only on a changed result: `_difference` compares every column and key. A plan puts such an output change and the new golden write in one chunk. Ref: `tests/golden.py` `_difference`
- **2026-12-09**: The `end_of_run` fill carries the open time of the lowest timeframe's last bar, though steps run at close times: replays of `orders` events must move `end_of_run` fills last, and broker work done "at step time" must skip `steps[-1]`, or the end-of-run trade gets charges dated after its exit (a swap did, B1-costs-margin R2.1). Ref: `Broker.finish`, `app/engine.py` `charge_swaps`
- **2026-12-10**: Check bridge and `bt mt5` logic without a socket through `fakes.MemoryClient` or `fakes.run_mt5` on `bridge.bridge` (the `bridge` fixture starts HTTP only when `.url` is read); keep real-HTTP tests `slow`. `fakes.py` imports `bridge` lazily: `golden.py` imports it in a subprocess without `mt5bridge` on the path. Ref: `tests/fakes.py`, `tests/conftest.py`

## Tool & Library Notes

- **2026-12-06**: The MT5 portable folder's `logs/` also holds `metaeditor.log`; the terminal journal is only `YYYYMMDD.log` (UTF-16 LE), so glob `[0-9]{8}.log`, not `*.log`. The account store is `Config/accounts.dat` (capital C). Ref: `mt5bridge/mt5ctl.py` `_newest_log`
- **2026-12-06**: MT5 build 6380 starts a built-in MCP server on `127.0.0.1:22346` inside the container (journal line `MCP started on ...`); it is not published. Ref: B0-mt5-terminal AC-10
- **2026-12-06**: `copy_rates_range` returns nothing when `from` is before the terminal's local history, even if the range overlaps it, or one stray bar from outside the range; the bridge drops out-of-range rows. Fetch history from the newest end. Ref: `mt5bridge/bridge.py` `_op_bars`
- **2026-12-06**: "Max bars in chart" (`[Charts] MaxBars`, default 100,000) also caps the bars `copy_rates_range` serves per symbol and timeframe; the history files on disk go deeper. `MaxBars=11000000` serves all of it. Ref: `mt5bridge/mt5ctl.py` `MAX_BARS`
- **2026-12-06**: `bt mt5 depth` on `local`, default MaxBars (100,000), run 2 (oldest bar Kyiv, bars), newest 2026-12-04: EURUSD M1 2026-08-31 11:32, 100,000; M5 2025-08-04 02:25, 100,000; H1 2015-07-13 00:00, 70,868; H4 1987-01-05 01:00, 46,590; D1 1981-06-29 01:00, 11,776.
- **2026-12-06**: Same run, GBPUSD M1 2026-08-31 11:04, 100,000; M5 2025-08-04 03:25, 100,000; H1 2015-07-13 00:00, 70,873; H4 and D1 1993-05-12 00:00, 44,951 and 8,728. XAUUSD M1 2026-08-21 06:55, 100,000; M5 2025-06-27 04:15, 100,000; H1 2015-07-13 01:00, 67,076; H4 2004-06-11 04:00, 34,452; D1 2004-06-11 00:00, 5,778.
- **2026-12-06**: Run 1 (first after start) matched run 2 except H4 and D1, still downloading: EURUSD H4 2009-10-27 (26,611), D1 2002-06-19 (6,358); GBPUSD H4 2011-04-01 (24,388), D1 2002-06-19 (6,357); XAUUSD H4 2009-10-27 (26,351). Read depth twice after a start.
- **2026-12-06**: `bt mt5 depth` on `local`, `MaxBars=11000000`, 2 identical runs, newest 2026-12-04: EURUSD M1/M5/H1/H4/D1 all from 1971-01-04 01:00 Kyiv, 10,127,691 / 2,077,399 / 180,536 / 50,649 / 14,421 bars; GBPUSD all from 1993-05-12 00:00, 9,977,093 / 2,064,424 / 174,761 / 44,951 / 8,728 bars.
- **2026-12-06**: Same runs, XAUUSD from 2004-06-11 (M1 07:18, M5 07:15, H1 07:00, H4 04:00, D1 00:00 Kyiv), 7,120,036 / 1,509,632 / 130,743 / 34,452 / 5,778 bars. Gap counts and longest gaps: `docs/guides/data-sources.md` 1.
- **2026-12-06**: Cost of full depth on `local`: `mt5` memory 434 MiB idle and ~600 MiB after `depth` with MaxBars 100,000; 476 MiB idle, 2.5 GiB peak and 2.4 GiB after with 11M. `app` peaks at 1.8 GiB; a run takes 6–7 min (9 min right after a restart). Terminal `history/` is 3.6 GB.
- **2026-12-06**: `MetaQuotes-Demo` oldest tick with bid and ask (`local`, bridge `ticks`, 1 h weekday probes then narrowed, boundary checked by whole days): EURUSD and GBPUSD 2011-12-18 22:00:08 UTC (Sunday open), XAUUSD 2025-05-27 07:36:28.082 UTC; none in the weeks before.
- **2026-12-06**: Ticks of 2026-11 (`local`), all with bid and ask, as Parquet (`time_msc` int64, `bid`, `ask` float64, pyarrow 26.0.1): EURUSD 5,522,913 ticks, 34.1 MiB snappy / 19.2 MiB zstd; GBPUSD 6,353,507, 38.7 / 21.4 MiB; XAUUSD 8,343,857, 67.1 / 43.8 MiB.
- **2026-12-06**: A `ticks` read of a month the terminal hasn't downloaded takes 20–90 s and may return nothing the first time; repeat it, and raise the 60 s read timeout for old ranges. After the probes `ticks/` held EURUSD 1.6 GB, GBPUSD 1.9 GB, XAUUSD 705 MB.
- **2026-12-06**: `MetaQuotes-Demo` demo expiry has no official rule: MQL5 forum reports deletion after about 1 month without a login; MT5 help says an expired demo is deleted and the journal says so. Ref: https://metatrader5.com/en/terminal/help/start_advanced/account_manage, https://www.mql5.com/en/forum/271539

- **2026-12-10**: The MT5 terminal ships the ZigZag source as UTF-16 `MQL5/Indicators/Examples/ZigZag.mq5` under `/home/mt5/.wine/drive_c/Program Files/MetaTrader 5/`; read it with `docker exec backtester-mt5 cat <path> | iconv -f UTF-16 -t UTF-8`. It is MetaQuotes' code: reimplement it, don't commit it. Ref: B1-mz-e50-core D-1

- **2026-12-07**: Wine is installed on the dev host (`/usr/bin/wine`), so a unit test that calls `mt5ctl.launch` with the default `CLOSE_CMD` runs a real `wine taskkill /im terminal64.exe` there and waits the full 45 s `STOP_TIMEOUT`. Always pass a fake `close_cmd` and a short `stop_timeout`. Ref: `tests/test_mt5ctl_launch.py`
- **2026-12-07**: `mcp` 2.x: FastMCP is `mcp.server.mcpserver.MCPServer`; a raised `ToolError` reaches the client as `Error executing tool <name>: <text>` and arg models ignore extra keys. For exact error text return `CallToolResult(is_error=True)`; refuse extras via `_strict`. Ref: `src/backtester/entrypoints/mcp_server.py`
- **2026-12-07**: `uvicorn --factory` sets up its plain-text logging before it calls `create_app`, so JSON log lines must be configured inside the factory (`json_logs()`), not with `logging.basicConfig` at import. Ref: `src/backtester/entrypoints/api.py`
- **2026-12-07**: pydantic strict mode refuses a JSON string for a `StrEnum` field in `model_validate(dict)`; give that field `Field(strict=False)`. `gt=0` lets `Infinity` from `json.loads` through; add `allow_inf_nan=False`. Ref: `src/backtester/domain/strategy/config.py` `RunConfig`
- **2026-12-09**: pydantic strict `Literal` compares with `==`, so it takes `true` for `1` and `1`/`0` for `Literal[True, False]`, while JSON Schema `enum` keeps booleans and numbers apart; `bt run` and `config_schema` then disagree (AC-31). Match choices by JSON kind, enum members by `.value`, before validation. Ref: `src/backtester/domain/strategy/params.py` `choice`
- **2026-12-07**: `docker compose run` without `-T` works with stdout piped (compose detects the TTY): `./bt.sh local run … | grep` exited 0. Ref: `bt.sh`
- **2026-12-08**: `GET /mcp` opens an event stream that never ends, so a test that GETs it hangs; probe MCP with POST and `Accept: application/json, text/event-stream`. Ref: `tests/test_api_spa.py`
- **2026-12-08**: `openapi-fetch` `createClient` keeps the `fetch` it saw at creation, so `vi.stubGlobal('fetch', …)` in a test is ignored; the client passes `fetch: (r) => globalThis.fetch(r)`. `openapi-typescript` 7.13 needs TypeScript 5 (pinned 5.9.3). Ref: `web/src/api/client.ts`
- **2026-12-08**: The first `bt data infer-calendar` on an empty M1 cache walks EURUSD back to 1971-01 (one bar a day before 1999): 1,347 period fetches: 533 s and peak RSS 256 MiB on `local`, 3,589 s on `server` (about 6× slower per fetch); a cached rerun takes 140 s on `local`. Ref: B1-reference-data AC-53
- **2026-12-09**: `MetaQuotes-Demo` cached M1 bar spreads are often 0 or flat (server, first month of a year): XAUUSD 2005-01 and 2010-01 all 0, EURUSD 2023-01 65 % 0; EURUSD 2005-01 flat 30, GBPUSD 40; 2020+ medians 3–13 points. Never trust a bar spread without a floor. Ref: B1-costs-margin D-1

- **2026-12-10**: In a `set -o pipefail` script, `sort … | head -10` exits 141 (SIGPIPE) once sort's output passes the 64 KB pipe buffer, so it passed on small samples and failed only on the real suite. Use `sed -n 1,10p`. Ref: `check.sh` budget warning
- **2026-12-10**: Random 0.3–3 s phases on tests that write SQLite or files (`test_catalog`, `test_api_runs` setup) were disk fsync stalls on the dev host, not slow tests (0.02 s alone). Don't mark them `slow`; `tests/conftest.py` puts pytest's basetemp in `/dev/shm`. Ref: `tests/conftest.py` `pytest_configure`
- **2026-12-10**: Compose interpolation takes a variable from the caller's shell over `--env-file`, so a `RESTIC_PASSWORD` or `BACKUP_DIR` exported in the shell silently overrides the target file in `dc`; the ops scripts don't guard it. Ref: `deploy/lib.sh` `dc`
- **2026-12-10**: When a test is sped up by thinning its data (one bar a day instead of one an hour), keep a bar on every boundary its assertions name, or the assertion passes whatever the code does: the month-cache test did, until `MONTH_STARTS` added a 00:00 bar per month. Ref: `tests/test_run_backtest.py` `DAILY`, test-time-budgets R2.1

## Recurring Errors & Fixes

- **2026-12-06**: `wine python.exe ...` fails with "ShellExecuteEx failed: File not found" because the Python installer runs with `PrependPath=0`. Call `C:\Python312\python.exe`, or rely on `WINEPATH=C:\Python312` set in the image. Ref: `mt5bridge/Dockerfile` ENV
- **2026-12-06**: `order_send` answers retcode 10027 `AutoTrading disabled by client` until Algo Trading is on: the startup config sets `[Experts] AllowLiveTrading=1`, `Enabled=1` (founder, 2026-12-06). Ref: `mt5bridge/mt5ctl.py` `startup_config`
- **2026-12-07**: A test that drives `bt mt5 info` or `smoke` hangs forever when its fake `monotonic` never advances: `checks.changed_tick` waits until 120 s pass. Make the fake `sleep` advance `monotonic`. Ref: `tests/test_local_time.py` `test_info_shows_its_time_in_bt_timezone`
- **2026-12-08**: A `BrokenPipeError` traceback from the `bridge` fixture showing up in a later test's stderr comes from a test that stops `bt` mid-request (SIGTERM): join the `process_request_thread` threads in its `finally`. Ref: `tests/test_bt_run.py` SIGTERM test

## Open Questions

_None yet._
