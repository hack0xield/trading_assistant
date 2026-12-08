# backtester

The backtesting project of Trading Assistant v2. It holds the four layer packages in `src/backtester/` and the import-linter `layers` contract between them (B0.8, ARCH-4.1), `check.sh`, which runs all checks without MT5, the `mt5` service (the MT5 terminal running headless under Wine and logged in to a demo account, B0.1, B0.2) with the bridge to it (B0.3), the broker profiles (B0.9), the `bt` command line in the `app` service (B0.4), the `api` service with the health endpoint, two spike MT5 endpoints and MCP (B0.6, B0.7), the deploy and ops scripts (B0.7), `bt run`: a strategy config run on cached bars into a stored, reproducible run (B1.25, B1-walking-skeleton), and the run viewer: a web UI that opens a run from its link with its candles, trades and recorded lines (B2.7, B2.11, B1-minimal-chart), and reference data: versioned datasets that runs read as of each bar, with the daily instrument specs snapshot of the `refdata` service and the trading calendar inferred from M1 bars (B1.7–B1.11, B1-reference-data). The planned features are in `docs/roadmap-backtester.md`.

- API (`api` service, port 8000 in the container, published on `127.0.0.1:${API_PORT}`; B0-deploy-skeleton):
  - `GET /api/v1/health`: 200 `{"status": "ok", "version": "<app image tag>", "mt5": {"connected": true, "server", "build", "mode": "demo"}}` while the bridge answers, the terminal is connected and the account is demo; otherwise 503 `{"status": "degraded", "version", "reason"}` with `bridge unavailable` (no answer within 5 s), `terminal not connected` or `not a demo account` (AC-20, AC-21, D-4). The `api` health check uses it, so `deploy.sh` waits for the bridge (AC-22).
  - `GET /api/v1/mt5/account`: `{login, server, trade_mode, margin_mode, leverage, currency}`, modes as names (`demo`/`contest`/`real`, `netting`/`exchange`/`hedging`) (AC-28, D-6).
  - `GET /api/v1/mt5/price?symbol=<plain symbol>`: `{"symbol", "close", "time"}` of the newest M1 bar of the last 7 days, time in UTC ISO 8601 (AC-26, D-6). A symbol that is not a plain symbol of the broker profile gets 422 `unknown symbol: <symbol>` with no bridge call (AC-27); no bar gives 404 `no bars in the last 7 days for <symbol>`.
  - Bridge errors on both MT5 endpoints: 503 `{"detail": "MT5 bridge unavailable"}` when the bridge doesn't answer, otherwise 503 with the bridge's cleaned error text (AC-31). The two endpoints are spikes; B4 may replace them (D-5).
  - `/mcp`: MCP over Streamable HTTP, stateless, with the read-only tools `get_price(symbol)` and `account_info()` (AC-25). Each tool makes one request to the matching REST endpoint at `API_SELF_URL` and returns its JSON; a non-2xx answer becomes a tool error whose text is the REST `detail` (AC-30, D-5). Extra arguments are refused. Through a tunnel: `claude mcp add --transport http backtester http://127.0.0.1:8000/mcp`.
  - Run endpoints, read-only, with no bridge call, so they answer the same while MT5 is down (B1-minimal-chart AC-12–AC-18). A `run_id` that is not 26 upper-case Crockford base32 characters, or has no folder under `runs/`, gets 404 `run not found: <run_id>` before any file is touched (AC-17). They are the start of the B4 API and may change until its versioned contract (D-4).
    - `GET /api/v1/runs/{run_id}`: `{"record", "metrics", "chart"}`, the stored `record.json` and `metrics.json` and whether the folder holds `bars.parquet` (AC-12).
    - `GET /api/v1/runs/{run_id}/trades`: `{"trades": [...]}`, the rows of `trades.parquet` in file order, times as `YYYY-MM-DDTHH:MM:SSZ` (AC-13).
    - `GET /api/v1/runs/{run_id}/chart`: `{"bars": {"time", "open", "high", "low", "close"}, "elements": [{"name", "time", "value"}]}`, one array per column, times as integer Unix seconds (UTC), elements sorted by name (AC-14, D-3). Over 200,000 bars: 422 `run has <n> bars; charts above 200,000 bars come with range loading`; no `bars.parquet`: 404 `no chart data for run <run_id>` (AC-15, AC-16, D-6).
    - Answers of 1 KiB and more are gzipped when the client accepts it (spec 7.1). The `api` service mounts the `runs` volume read-only (AC-19).
  - Web UI: every other path that is not under `/api` or `/mcp` gets a built file from `BT_WEB_DIST`, or `index.html` (no-cache) for a client route such as `/runs/<run_id>` (AC-20). An unknown path under `/api` stays a JSON 404 for every method; a known one with another method gets 405 (AC-21). Without a build, UI paths answer 404 `web UI not built`.
  - Logs: one JSON line per request on stdout, `{"time", "method", "path", "status", "ms"}` (AC-24); uvicorn's and the libraries' own lines are JSON on stderr (spec 7.4).
- Env vars: in `deploy/targets/<target>.env` (copy `<target>.env.example`, `chmod 600`). The scripts read it as `KEY=VALUE` lines, never as shell code, refuse a value with a control character and never print a secret (9.3, AC-18):
  - `DOCKER_CONTEXT`: the Docker context; `default` for `local`, required for any other target. `deploy.sh` creates it with host `ssh://$SSH_TARGET` when it is missing (AC-5).
  - `SSH_TARGET`: an alias in `~/.ssh/config` (host, user `trading`, key); required for any target but `local`.
  - `API_PORT`: the host port of the API on `127.0.0.1`, default 8000 (AC-23). `WAIT_TIMEOUT`: seconds `deploy.sh` waits for healthy services, default 300.
  - `WEB_BASE_URL`: the base of the run links `bt run` prints, `http://localhost:8000` on both targets; on the server the link opens through the SSH tunnel (B1-minimal-chart AC-7, AC-10, D-5). Required: without it, `docker compose` (and so every script) stops with `WEB_BASE_URL is missing or empty`.
  - `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`: the demo account the terminal logs in to. All three are required; `docker compose` refuses to start and names any that is missing or empty (B0-mt5-terminal AC-8, AC-4). `local` and `server` use different demo accounts (B0-mt5-terminal D-5).
- Env vars of `bt` and `api` (set by `compose.yaml`, the image or `./bt.sh`, not in the target file): `MT5_BRIDGE_URL`, default `http://mt5:8100`; `BT_BROKERS_DIR`, default `brokers`; `BT_CACHE_DIR`, default `data/price-cache`; `BT_DB_PATH`, default `data/db/backtester.sqlite3`; `BT_RUNS_DIR`, default `runs`; `BT_DEFINITIONS_DIR`, the dataset definitions, default `datasets`; `BT_DATASETS_DIR`, the stored dataset versions, default `data/datasets`; `BT_WEB_DIST`, the built web UI the `api` service serves, default `web/dist` (paths relative to the working directory, `/app` in the image, where the volumes mount); `BT_TIMEZONE`, the IANA zone `bt` shows times in, UTC when unset (B1-walking-skeleton AC-40, AC-41); `APP_VERSION`, the app image tag, set at build; `API_SELF_URL`, where the MCP tools reach the REST API, default `http://127.0.0.1:8000`. The `app` service also gets `MT5_LOGIN` and `MT5_SERVER` from the target file, never `MT5_PASSWORD` (AC-48).

## The `mt5` service

```mermaid
flowchart LR
  env["deploy/targets/local.env"] -->|MT5_* via compose environment| sup
  subgraph c["container backtester-mt5"]
    sup["supervisord"] --> xvfb["Xvfb :99"]
    sup --> vnc["x11vnc :5900"]
    sup --> launch["mt5ctl.py launch"]
    sup --> journal["mt5ctl.py journal"]
    sup --> wrap["mt5ctl.py bridge"]
    wrap -->|"once the terminal runs"| bridge["bridge.py :8100 (Windows Python, MetaTrader5)"]
    bridge --> term
    launch -->|"/run/mt5/startup.ini (tmpfs, 0600, deleted after login)"| term["terminal64.exe /portable (Wine)"]
    check["mt5-check (health check)"] --> probe["probe.py (Windows Python, MetaTrader5)"]
    probe --> term
  end
  term --- vol[("volume mt5-terminal: the terminal's portable folder")]
  app["app: bt (Linux, docker compose run)"] -->|"JSON over HTTP, compose network"| bridge
  app --> prof["brokers/&lt;id&gt;.json"]
  api["api: uvicorn, REST and /mcp (Linux)"] -->|"JSON over HTTP, compose network"| bridge
  api --> prof
  mcp["MCP client (Claude Code)"] -->|"SSH tunnel to 127.0.0.1:8000"| api
```

- Image `backtester-mt5:<tag>` from `mt5bridge/`, tagged with the short git tree hash of `mt5bridge/` (B0-deploy-skeleton D-2): Debian 13, WineHQ staging (stable can't run MT5 build 6380), Windows Python 3.12 with `MetaTrader5`, and the terminal installed at build time by the generic MetaQuotes installer (B0-mt5-terminal D-1, D-2, D-4).
- The terminal logs in by itself from a startup config written before each start and deleted once it is logged in or after 180 s (D-3). The password is kept only in the container's environment and the terminal's own account store (AC-9).
- The startup config also turns on Algo Trading with DLL imports off (`[Experts]` `AllowLiveTrading=1`, `Enabled=1`, `AllowDllImport=0`); without it every bridge order fails with retcode 10027 (B0-mt5-bridge AC-36, D-12).
- The startup config also sets `[Charts] MaxBars=11000000` (`mt5ctl.py` `MAX_BARS`). That limit caps the bars the terminal serves per symbol and timeframe, and the default of 100,000 holds only about 3 months of M1 (B0-data-sources AC-7, D-5). Full depth costs about 2.5 GiB of memory in `mt5` while it is read.
- The volume `mt5-terminal` holds only the terminal's folder (program, data, its own updates). Wine, Windows Python and `MetaTrader5` come from the image, so a rebuilt image reaches an existing volume (D-6).
- `mt5-check` is the health check. It exits 0 with `logged in: login=<login> server=<server> mode=demo build=<build>`, or 1 with `MT5 not logged in: <last journal line>`, `not a demo account` or `wrong account: login=<login>, expected <MT5_LOGIN>` (AC-2 to AC-4, AC-12). A failure is also written to the container's log.
- On stop, `mt5ctl.py launch` closes the terminal without force (`wine taskkill /im terminal64.exe`, no `/f`) and waits up to 45 s, then falls back to SIGTERM and SIGKILL of the terminal's own process group; it logs `mt5ctl: closing terminal` and `mt5ctl: terminal exited after <n> s` (B0-deploy-skeleton AC-33, D-8). The terminal runs in its own process group so the supervisor's group stop can't reach it first. `docker stop backtester-mt5` takes about 4 s on `local`.
- When the terminal exits, the supervisor restarts it in the same container (AC-7). When a program fails for good, the container exits and Docker restarts it.
- `container_name` blocks a second `mt5` container on one Docker host (AC-11). The only published port is debug VNC on `127.0.0.1:5900` (AC-10).
- The container log shows the supervisor's output and the terminal journal as UTF-8 lines.

## The bridge and broker profiles

- `mt5bridge/bridge.py` runs in Windows Python in the `mt5` container, started by `mt5ctl.py bridge` once the supervisor reports the terminal running (B0-mt5-bridge AC-34, D-10). It answers `POST /<op>` on port 8100 of the compose network only, never published (AC-2). The operations are `health`, `account`, `symbols`, `bars`, `ticks`, `positions`, `open` and `close`; any other is refused (AC-1).
- `symbols` answers per name `known`, `volume_min`, `digits`, `last_tick_msc`, `contract_size` and `currency_profit`, the last four `null` for an unknown name (B1-walking-skeleton AC-16).
- Errors come back as `{"error": "<text>"}`: `MT5 not connected` for every operation but `health` (AC-6), `unknown symbol: <name>` (AC-8), `too many rows: <n> > <limit>, split the range` above 100,000 bars or 1,000,000 ticks (AC-7), `not a demo account, no order placed` for `open` and `close` on a non-demo account (AC-5, D-5).
- One lock serialises every `MetaTrader5` call (AC-4, D-9). The bridge never holds the password and logs one JSON line per request: operation, duration, result (AC-11). It exits when the terminal is gone for 60 s and the supervisor restarts it; it never starts a terminal itself (AC-10, AC-35).
- The bridge speaks raw server times and broker symbol names. `adapters/mt5/client.py` converts times to UTC and plain names to broker names through the broker profile (AC-12 to AC-15, D-2).
- A broker profile is `brokers/<id>.json`: `id`, `mt5_server`, `server_time` `{zone, shift_hours}` (server time = wall time in the IANA zone plus `shift_hours`), `symbols` (plain → broker name) and `demo_expiry` `{rule, source}` (D-3, D-4). `bt` picks the one whose `mt5_server` is the account's server and exits 1 with `no broker profile for server <server>` if none matches; a broken file or a duplicate server stops it naming the file (AC-16, AC-17). The only one is `metaquotes-demo.json` (`Europe/Athens`, 0; facts and sources in `INSIGHTS.md`).

## Historical runs (`bt run`)

```mermaid
flowchart LR
  cfg["strategies/&lt;type&gt;/&lt;name&gt;.json"] --> cli["bt run (entrypoints/cli.py)"]
  cli -->|"checks: BT_TIMEZONE, config, type, dates, MT5_LOGIN/MT5_SERVER"| uc["run_backtest (app/backtest.py)"]
  uc --> cat[("SqliteCatalog: mt5_accounts<br/>volume db")]
  uc --> ds[("FileDatasetStore: instrument_specs, listed datasets<br/>volume datasets")]
  uc --> cache[("ParquetPriceCache<br/>volume price-cache")]
  uc -->|"only when specs or a period are missing"| term["Mt5Terminal → bridge"]
  uc --> eng["run_engine: SampleMaCross, SimulatedBroker"]
  eng --> met["metrics"]
  uc --> runs[("RunFiles: runs/&lt;run_id&gt;/<br/>volume runs")]
```

- `./bt.sh <target> run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31 [--seed <n>]` (AC-1, AC-46). `--from` and `--to` are broker days: the run uses the bars that open from `<from>` 00:00 to `<to>`+1 day 00:00 in broker server time (AC-42, D-2).
- Config (AC-2): a JSON object with exactly `type`, `symbol` (a plain symbol of the broker profile), `timeframe` (`M1`, `M5`, `M15`, `M30`, `H1`, `H4`, `D1`), `volume` (lots, above 0, default 1.0), `spread_points` (integer ≥ 0) and `params`. The only strategy type is `sample_ma_cross` (`domain/strategy/sample_ma_cross.py`, version `1`): `fast` 2–200 (default 10) below `slow` 3–500 (default 30); when the fast SMA of the close crosses above the slow one it closes a short and buys, below it closes a long and sells (AC-28, AC-29). The committed config is `strategies/sample_ma_cross/eurusd_h1.json` (fast 10, slow 30, spread 10 points), copied into the image (D-6).
- Before any bridge request `bt run` exits 1 with one line: `unknown time zone in BT_TIMEZONE: <value>`, `bad WEB_BASE_URL: <value>` (not `http://` or `https://`, or holding whitespace or a control character; B1-minimal-chart AC-9), `<file>: not a readable JSON file: …`, `<file>: <field>: <message>`, `unknown strategy type: <type>`, `bad date: <value>`, `--from is after --to`, `MT5_LOGIN and MT5_SERVER must be set` or `MT5_LOGIN must be a number` (AC-3, AC-4, AC-6, AC-9, AC-41).
- Account and broker profile (D-3): SQLite table `mt5_accounts` holds login, server, profile id and the time added. A stored account uses its profile with no terminal call (AC-10); a new one gets the profile whose `mt5_server` is `MT5_SERVER` and is stored (AC-11). Errors: `no broker profile for server <server>`, `broker profile <id> of account <login> on <server> not found` (AC-12), `<symbol> is not in broker profile <id>` (AC-5). The terminal is reached only when the symbol has no `instrument_specs` row or a cache period is missing; its first call is `account`, and a different login or server stops the run with `the terminal is logged in to <login> on <server>, not <MT5_LOGIN> on <MT5_SERVER>` (AC-13).
- Instrument data: digits, contract size and profit currency come from the `instrument_specs` row as of the first bar's known time; the earliest row also applies before its own date (B1-reference-data AC-25, AC-35, D-6). A symbol with no row gets a snapshot first, as `bt data snapshot-specs` takes it (AC-36). A symbol the broker doesn't know exits with `unknown symbol: <broker name>` (AC-51); profit in another currency than USD exits with `<symbol> pays profit in <currency>; only USD is supported yet` (B1-walking-skeleton AC-15, D-5). `bt` drops the old `instruments` table when it opens the database (AC-37).
- Price cache (D-7): `data/price-cache/<profile>/<symbol>/<timeframe>/<period>.parquet`, one file per calendar year in UTC (a month for M1), columns `time` (timestamp ms UTC), `open`, `high`, `low`, `close`, `tick_volume`, `spread`. A period that has ended (one bar after its end) and is missing is fetched once and stored; an unfinished period is fetched on every run and never stored; a period that hasn't started is not requested; an empty answer stores nothing (AC-17–AC-19). Each fetch prints `fetched <symbol> <timeframe> <period>: <n> bars` to stderr (AC-22). Files are written to a temporary name and renamed, so a stopped run leaves a whole file or none (AC-21). A run whose account, instrument and periods are all stored makes no bridge request (AC-20); the sample run starting 2025-01-01 00:00 server also touches 2024 in UTC. A bar with a non-finite price stops the run with `bad bar from MT5: <symbol> <timeframe> <time>` (6.11).
- Engine (`app/engine.py`, engine version `1`): the strategy sees bars 0…i only (AC-23). A market order placed on bar i fills at bar i+1's open: a buy at the bid open plus `spread_points` points, a sell at the bid open; orders on one bar fill in the order placed, so `close()` then `buy()` reverses (AC-24). An order on the last bar is dropped (AC-25); a position still open is closed at the last close, a long at the bid and a short at the bid plus the spread, with `end_of_run` (AC-26). An order that would leave a second position open raises `OrderRefused`, and any strategy error stops the run with `strategy <type> failed at <bar time>: <error>` (AC-8, AC-27). A trade's result is `(exit − entry) × direction / point` points (1 decimal) and `(exit − entry) × direction × contract size × volume` USD (2 decimals) (AC-30). `ctx.rng` is `random.Random(seed)`, the seed being `--seed` or 0 (AC-32).
- Determinism (D-8): ruff `TID251` fails `./check.sh` when `domain` or `app` imports `time`, `random`, `secrets` or `uuid` or calls `datetime.now`, `utcnow`, `today` or `date.today` (AC-33).
- A run is `runs/<run_id>/` with a new ULID as its ID (AC-34): `record.json` (run ID, creation time, strategy type and version, engine version, `APP_VERSION`, account, broker profile id and file SHA-256, instrument, timeframe, period as given and in UTC, the config with defaults and its SHA-256, seed, bar count, first and last bar time and a SHA-256 of the bars; AC-35; and `datasets`: for each listed dataset and `instrument_specs`, sorted by name, `name`, `profile` (the profile ID, or `global`), `version`, `rows_sha256` and `earliest_used`, B1-reference-data AC-29), `metrics.json` (`trades`, `wins`, `win_rate` (null with no trades), `net_points`, `net_usd`, `starting_balance` 100,000, `final_balance`, `max_drawdown_points`, `max_drawdown_usd` of the closed-trade balance; AC-37) and `trades.parquet` (`direction` `long`/`short`, `entry_time`, `entry_price`, `exit_time`, `exit_price`, `volume`, `points`, `usd`, `exit_reason` `signal`/`end_of_run`; AC-36), `bars.parquet` (every bar the run ran on, oldest first: `time` (timestamp ms UTC), `open`, `high`, `low`, `close`, `tick_volume`, `spread`; their SHA-256 is `bars.sha256` of `record.json`; B1-minimal-chart AC-1, D-1) and `elements.parquet` (`name`, `time`, `value`: one row per recorded value, sorted by name, then time; AC-4). Stored times are UTC. The same config, period and seed on the same cached bars give byte-identical `metrics.json`, `trades.parquet`, `bars.parquet` and `elements.parquet` (AC-31, B1-minimal-chart AC-6).
- Lines on the chart: a strategy calls `ctx.record(name, value)` to store `value` as the line `name` at the current bar's open time (B1-minimal-chart AC-2, D-2). A value that is not a finite number (NaN, infinity, a bool, a non-number) or a name recorded twice on one bar fails the run like any strategy error, and no run folder is written (AC-3). `sample_ma_cross` records `SMA <fast>` and `SMA <slow>`, the values it compares, from the first bar each is defined on (AC-5).
- The run is written into `runs/.partial/<run_id>/` and renamed into place; on an error, Ctrl-C or SIGTERM (exit 143) the staging folder is removed, and an existing run folder is never written into (AC-38).
- Summary on stdout, in order (AC-39): `times: <zone or UTC>`, `run: <id>`, `strategy: <type> <version>`, `symbol: <symbol> <timeframe>`, `period: <from> 00:00 server .. <to+1> 00:00 server`, `period: <start> .. <end>` in the local zone, `bars: <n>, first <time>, last <time>`, `trades: <n>, wins <w>, win rate <x.x> %` (`-` with no trades), `net: <points> points, <usd> USD`, `balance: <start> -> <final> USD`, `max drawdown: <points> points, <usd> USD`, `folder: runs/<id>`, then `link: <WEB_BASE_URL>/runs/<id>` with any trailing `/` of the base removed, or `WEB_BASE_URL not set; no run link` on stderr when it is unset or empty (B1-minimal-chart AC-7, AC-8). Times are `YYYY-MM-DD HH:MM ±HH:MM` (AC-40).
- Compare two runs' files on a target: `docker --context <ctx> compose --env-file deploy/targets/<target>.env run --rm --no-deps --entrypoint sha256sum app runs/<id1>/metrics.json runs/<id2>/metrics.json` (likewise `trades.parquet`).

## Reference data (`bt data`)

```mermaid
flowchart LR
  def["datasets/&lt;name&gt;.json<br/>(BT_DEFINITIONS_DIR)"] --> cmd["bt data import / list /<br/>snapshot-specs / infer-calendar"]
  file["CSV or Parquet file, or stdin"] -->|import| cmd
  term["Mt5Terminal → bridge symbols"] -->|snapshot-specs| cmd
  cache[("price cache M1")] -->|infer-calendar| cmd
  cmd --> store[("FileDatasetStore<br/>data/datasets/&lt;name&gt;/&lt;scope&gt;/v&lt;n&gt;/<br/>volume datasets")]
  refdata["refdata service<br/>daily 00:30 UTC"] -->|snapshot| store
  store --> run["bt run: as-of reads"]
```

- Definitions (B1-reference-data AC-1, AC-2, AC-40): one JSON file per dataset in `datasets/`, copied into the image: `name`, `kind` (`effective_dated` with `valid_from`, `events` with `time` and an optional `published`, or `series` with `time`), `scope` (`global`, or `broker` for one version line per broker profile, D-4), `description`, `key`, `columns` (`text`, `integer`, `number`, `bool` or `time`; `<type>?` may be empty; `{"type": "text", "values": […]}` limits the values) and, optionally, `earliest_applies_before`. Unknown fields are refused. A bad file stops every `bt data` command and `bt run` with `bad dataset definition <file>: <reason>` (AC-3); `./check.sh` checks the committed ones (AC-4). Committed: `instrument_specs` (AC-32) and `trading_calendar` (AC-40), both `effective_dated`, scope `broker`, key `symbol`.
- Versions (AC-12, AC-13, AC-14, D-3): `data/datasets/<name>/<global or profile>/v<n>/` holds `rows.parquet` (rows sorted by key, then time; times UTC) and `meta.json` (the definition copy and its SHA-256, the source name and the SHA-256 of its bytes, the SHA-256 of the rows, the row count, the first and last time, the import time and the profile). A version is written to `.partial/` and renamed into place, so two imports at once get different numbers (AC-15). No command changes or deletes a version; reads use the stored definition copy (AC-48).
- `./bt.sh <target> data import <dataset> <file or -> [--profile <id>]`: stores a CSV (UTF-8, optional BOM, header row) or Parquet (detected by `PAR1`) file as the next version and prints `imported <dataset> v<n>[ for <profile>]: <rows> rows, <first> – <last>` (AC-5, AC-7). `-` reads stdin, so `./bt.sh server data import vix - < vix.csv` imports a file from the caller's machine (AC-6, D-10). A broker dataset goes to `--profile` or to the profile of `MT5_LOGIN` and `MT5_SERVER`, with no terminal request (AC-16, AC-17). Values follow AC-47 (`true`/`false`, integers without `.0`, finite numbers, times with `Z` or `±HH:MM`; an empty field is no value). A bad file exits 1 with up to 10 lines `<file or stdin>:<row>: <column>: <message>` and `… and <n> more` (AC-8). A file over 200 MB exits with `file too large: <size> MB > 200 MB` (AC-10); an unknown dataset with `unknown dataset: <name>; known: <names>` (AC-9). Rows equal to the latest version's print `unchanged: <dataset> v<n>` and store nothing (AC-11).
- `./bt.sh <target> data list [<dataset>]`: the latest version of each dataset, per profile for a broker dataset, as `<name> <kind> <profile or global> v<n>: <rows> rows, <first> – <last>, imported <time>`, or `<name> <kind> <profile or global>: no versions`; with a dataset, every version newest first, ending `, source <source>` (AC-18, AC-19). Times in `BT_TIMEZONE` (AC-20).
- `./bt.sh <target> data snapshot-specs`: after the account check, one `symbols` request for the profile's symbols; a new version holds the previous rows plus one row at the snapshot time for each symbol whose values changed or that is new (AC-34). An unknown symbol exits 1 with `unknown symbol: <name>` and stores nothing (AC-51); so does an answer that is not one entry per symbol or lacks an AC-33 field, such as one from a bridge older than the app, with `MT5 bridge sent an unexpected answer: symbols` (AC-54).
- `./bt.sh <target> data infer-calendar`: reads every profile symbol's M1 bars through the price cache, oldest period first, fetching only ended periods the cache lacks, and stores one `trading_calendar` row per symbol and broker day up to the last day of the last ended M1 period (AC-41, D-8). For a symbol without rows it walks back month by month to the first empty period and finds the oldest bar by halving (about 16 requests), printing `first <symbol> M1 bar: <time>` to stderr (AC-53, D-12). A day is `unknown` before the first day with 60 M1 bars, `closed` without bars, `open` otherwise; a Monday to Thursday followed by an open day gets the longest hole of at least 30 min between 20:00 and 03:00 server time as its break (AC-42, AC-43). With no M1 bars for any symbol it exits 1 with `no M1 bars for any symbol of broker profile <id>`.
- In a run (AC-21–AC-31): a config's `datasets` lists names, optionally pinned as `<name>@<n>`; unpinned ones use the latest version when the run starts. Before any bar request `bt run` exits 1 with `unknown dataset: <name>`, `dataset <name> has no versions; import it with bt data import`, `dataset <name> has no version for broker profile <id>`, `dataset <name> has no version <n>` or `<config>: datasets: <name> is listed twice` (AC-22, AC-50). The strategy reads `ctx.dataset(<name>).row(*key)` and `.events(start, end)` as of the bar's known time, its open plus the timeframe (AC-23–AC-26, AC-49); an unlisted name fails the run with `dataset <name> is not listed in the config` (AC-28). A version whose first time is after the run's start, or, for a `series` or `events` dataset, whose last time is before the run's end, prints `warning: dataset <name> v<n> covers <first> – <last>, not the whole run period`; an `effective_dated` row holds until a newer one replaces it, so such a set never warns for its end (AC-31, D-14). For a set with `earliest_applies_before`, such as `instrument_specs`, a late start prints `note: dataset <name> v<n> starts <first>; earlier bars use its earliest values` instead.
- `refdata` service (AC-38, AC-39, AC-52, D-7, D-13): `python -m backtester.entrypoints.refdata` snapshots the instrument specs of the account's profile at start when none succeeded that UTC day, then daily at 00:30 UTC; a failed snapshot, the bridge being down or its answer malformed included, is retried every 15 min that day (AC-39, AC-54). One JSON line per attempt on stdout: `{"time", "event": "snapshot", "profile", "outcome": "stored"|"unchanged"|"failed", "version" or "error"}`. It exits 1 at start on an unusable `MT5_LOGIN` or `MT5_SERVER`, no broker profile or a database it can't open, and stops on SIGTERM. Its health check, `--health`, passes only when a snapshot succeeded within 25 h, read from the SQLite table `specs_snapshots` that `bt data snapshot-specs` also writes, so `./deploy.sh` waits for the first snapshot (AC-44).

## Web UI (`web/`)

```mermaid
flowchart LR
  link["bt run: link: WEB_BASE_URL/runs/&lt;id&gt;"] --> browser["browser /runs/&lt;id&gt;"]
  browser -->|"index.html, assets (BT_WEB_DIST)"| api["api service"]
  browser -->|"GET /api/v1/runs/&lt;id&gt;, /trades, /chart"| api
  api -->|read-only| runs[("runs/&lt;id&gt;/: record.json, metrics.json,<br/>trades.parquet, bars.parquet, elements.parquet")]
```

- React 19 + TypeScript on Vite, TanStack Query, React Router, shadcn (Tailwind v4), Lightweight Charts 5; the API client is generated from the API's OpenAPI schema (`openapi-typescript` + `openapi-fetch`). Versions are pinned exactly in `web/package.json`. Rules: the `react-spa` skill.
- `/runs/<run_id>`, the run viewer (B1-minimal-chart AC-23–AC-32): a header with the strategy type and version, symbol and timeframe, the period in broker server time and in the browser's local time (`YYYY-MM-DD HH:MM ±HH:MM`) and `Times in <zone>`; then the candlesticks with the time axis and crosshair in the browser's zone, ▲ below the bar for a long entry, ▼ above it for a short entry, ● at the exit price on the exit bar, and one line per recorded element, labelled with its name. Bars stay in UTC seconds; only the labels are local (ARCH-7.6). Other states: `Loading run <id>…`; `Run <id> not found.`; `This run was stored before charts; run it again to chart it.` for runs without `bars.parquet`; the 422 text for runs over 200,000 bars; `No trades in this run.`; `Could not load run <id>: <status or "no answer">` with a Retry button that repeats only the failed requests. The UI reads runs only through the run endpoints (AC-22).
- `/` shows `Open a run from its link; bt run prints it.`; any other path `Page not found.` (AC-33).
- Commands, in `web/`: `npm ci` (once, and after `package-lock.json` changes); `npm run dev` (Vite dev server, `/api` proxied to `http://127.0.0.1:8000`); `npm run build` (into `web/dist`); `npm run test` (Vitest); `npm run e2e` (Playwright at 1440×900 against `tests/e2e_app.py`, which writes two fixture runs with the real engine and serves them with the build on port 8765; needs `npm run build` first); `npm run check` (Biome, `tsc`, Vitest and the schema check).
- After an API change: `uv run python -m backtester.entrypoints.openapi > web/openapi.json`, then `npm run gen:api` in `web/`. `tests/test_openapi_schema.py` and `npm run check:api` fail on a stale schema.
- `./check.sh` runs `npm run check` after pytest; without `web/node_modules` it fails with `run npm ci in web/`.
- Image: a `node:22-slim` stage (pinned by digest) runs `npm ci && npm run build`; the app image copies only `web/dist` to `/app/web/dist` and has no Node. On `local`, an uncommitted change under `web/` tags the app image `-dirty`, like one under `src/`.

## Deploy and ops

```mermaid
flowchart LR
  dep["./deploy.sh &lt;target&gt;"] --> tgt["load deploy/targets/&lt;target&gt;.env"]
  tgt --> git{"git tree clean?<br/>(server only)"}
  git --> tags["APP_TAG = commit short SHA<br/>MT5_TAG = tree hash of mt5bridge/<br/>-dirty on local"]
  tags --> ctx["docker context (ssh://SSH_TARGET), docker info"]
  ctx --> img{"tag on the target?"}
  img -->|"yes, not dirty"| tag["docker tag &lt;repo&gt;:&lt;tag&gt; &lt;repo&gt;:current"]
  img -->|"no or dirty"| build["compose build &lt;service&gt;"]
  tag --> up["compose up -d --remove-orphans --wait"]
  build --> up
  up -->|healthy| prune["prune: keep 3 tags per image"] --> status["./status.sh"]
  up -->|"not healthy in WAIT_TIMEOUT"| fail["compose ps, last 100 log lines, exit 1"]
```

Run from `backtester/`; `<target>` is `local` or `server`. Each script prints every `docker` command to stderr before it runs it (AC-17).

- `./deploy.sh <target>`: deploys and exits with `status.sh`'s code (AC-1). Every service runs the `current` tag of its image: `backtester-app:<commit short SHA>` (`api`, `refdata` and `app`) and `backtester-mt5:<tree hash of mt5bridge/>` (AC-9, D-2). A tag already on the target is reused, so a commit that doesn't touch `mt5bridge/` leaves the `mt5` container running (AC-10); an unchanged deploy takes about 3 s on `local`. Any target but `local` refuses uncommitted changes (`working tree not clean`); `local` deploys them as `<tag>-dirty` for the image whose files changed (AC-7, AC-8, D-9). It exits 1 with `cannot reach Docker on <target>` when the daemon doesn't answer within 60 s (AC-6). When a service isn't healthy within `WAIT_TIMEOUT`, it prints `compose ps` and the last 100 log lines of each unhealthy service, leaves the containers running and exits 1 (AC-12). After a good deploy it keeps the 3 newest tags of each image, never one a container uses, and removes the project's untagged images (AC-11).
- `./status.sh <target>`: `images: app <tag> mt5 <tag>`, one line per service `<service> <state> <health> started <YYYY-MM-DD HH:MM:SS ±HH:MM>` in the time zone of the machine it runs on (B1-walking-skeleton AC-45), `health: <body of GET /api/v1/health>`, and `disk:` lines for each `backtester_*` volume and for `/` (AC-13). Exit 0 only when `mt5`, `api` and `refdata` are running and healthy (AC-14, B1-reference-data AC-52).
- `./bt.sh <target> <bt arguments>`: `compose run --rm -e BT_TIMEZONE=<zone> app bt <bt arguments>` on the target, exiting with `bt`'s code (B1-walking-skeleton AC-43). The zone is `TZ` when it is an IANA name, otherwise the target of `/etc/localtime` under `zoneinfo/`; with neither it prints `local time zone unknown, showing UTC` and passes no zone (AC-44).
- `./logs.sh <target> [service] [--since <duration>]`: the last 200 lines, then follows (AC-15).
- `./stop.sh <target>`: `compose stop`, then stops any other running container of the project, such as a `bt` run; removes no container or volume (AC-16). No script removes a volume, so the price cache, the database, the runs and the dataset versions survive deploys and stops (B1-walking-skeleton AC-48, B1-reference-data AC-45).
- `deploy/bootstrap.sh server`: hardens the server once, safe to run again (ARCH-6.8, D-7). It refuses with `no SSH key for <user>; refusing to turn off password login` when the SSH user has no key (AC-37), then runs its remote part with `sudo` (it asks for the password through `ssh -t`). The remote part checks, changes only what differs and prints `ok <item>` or `changed <item>`: Docker from Docker's apt repository with the compose plugin, enabled at boot, the user in the `docker` group; `/etc/docker/daemon.json` with `live-restore` and the `local` log driver (20 MB × 5), restarting Docker only when it changed; `/etc/ssh/sshd_config.d/00-hardening.conf` with password, keyboard-interactive and root login off; ufw deny incoming, allow only `22/tcp`; at least 2 GB of swap; clock sync (AC-34 to AC-36, AC-38).
- Server access: published ports bind to `127.0.0.1` on every target (AC-23, D-3). Reach the API and MCP on the server through `ssh -L 8000:127.0.0.1:8000 vultr-trading-app` (use another local port, e.g. `18000:127.0.0.1:8000`, while the local stack holds 8000), debug VNC through `ssh -L 5900:127.0.0.1:5900 vultr-trading-app`.
- SSH alias for the server, in `~/.ssh/config` on the admin's machine. The `Control*` lines reuse one SSH connection for all the `docker --context server` calls of a deploy: 0.3 s per call instead of 1.9 s (deploy-ops 8.3).

  ```
  Host vultr-trading-app
      HostName <server IP>
      User trading
      IdentityFile ~/.ssh/<key>
      IdentitiesOnly yes
      ControlMaster auto
      ControlPath ~/.ssh/cm-%r@%h:%p
      ControlPersist 10m
  ```

  The first call after 10 idle minutes opens a new shared connection. If the server's SSH settings change, close the old one with `ssh -O exit vultr-trading-app`.

## Commands

- Look at the terminal: `vncviewer 127.0.0.1:5900` or `remmina -c vnc://127.0.0.1:5900` locally, through the SSH tunnel on the server.
- `bt` runs on the deployed `backtester-app:current` image: `./bt.sh <target> <command>`, or by hand `docker --context <DOCKER_CONTEXT> compose --env-file deploy/targets/<target>.env run --rm -T app bt <command>` (ARCH-6.9); on `local` the context is `default`.
- Prove the path: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 smoke [--symbol EURUSD]`. It prints the account, the newest 10 of the last 3 days' M1 bars and the count of the last 60 s of ticks, waits up to 120 s for a new tick, then opens and closes a buy of the minimum volume with magic `990001` and comment `bt-smoke`, and exits 0 (AC-20, AC-21). It closes only its own position (AC-22) and exits 1 when the market is closed, a netting account already holds the symbol, the order is rejected, or the close fails 3 times (`position <ticket> left open`) (AC-23 to AC-25, AC-33). Times are printed in `BT_TIMEZONE` as `YYYY-MM-DD HH:MM:SS ±HH:MM`, UTC without it (B1-walking-skeleton AC-40).
- Check the broker profile: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 info`. It prints the account, each profile symbol with its broker name, and compares the server time measured from a new tick with the profile's rule; a mismatch exits 1 (AC-27, AC-28).
- History depth: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth`. It prints one line per profile symbol and timeframe (M1, M5, H1, H4, D1): the oldest and newest bar in `BT_TIMEZONE` (`YYYY-MM-DD HH:MM ±HH:MM`), the bar count, the gap count and the longest gap in hours. A gap is a break of more than 3 h that another profile symbol trades through (B0-data-sources AC-1 to AC-6). Run it twice after a start; a full read takes 6–9 min. Data sources and manual fetch steps: `../docs/guides/data-sources.md`.
- Container tests: `uv run pytest -m mt5`. They need `deploy/targets/local.env`, take a few minutes, and delete and recreate the `backtester_mt5-terminal` volume. `tests/test_mt5_bridge_container.py` keeps the volume and places one demo order through `smoke`; it skips that test while the market is closed. `tests/test_deploy_local.py` runs `./deploy.sh local` several times, stops `backtester-mt5` once and deploys again.
- Script tests run `deploy.sh`, the ops scripts and `bootstrap.sh` in a git copy of the project with a fake `docker` and `ssh` (`tests/bin/`, `tests/scripts.py`), never against real Docker or the server.

Never print `docker compose config`: it shows the password.
