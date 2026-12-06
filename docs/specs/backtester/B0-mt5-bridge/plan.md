# Plan: B0 MT5 bridge, broker profile and broker facts

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b0-mt5-bridge` · Workflow: single-agent

## 1. Constraints

- 1.1 Only `mt5bridge/bridge.py` (Wine Python, stdlib and `MetaTrader5` only) imports `MetaTrader5`, and only inside its `main()`; everything else takes the module as an argument, so Linux tests pass a fake. No code under `src/` imports it. — ARCH-3.5, D-1
- 1.2 The bridge is broker-agnostic: requests and answers carry raw server times as integer seconds (ticks: `time_msc` integer ms) and broker symbol names. Every server↔UTC and plain↔broker conversion is in the client, through the profile. — D-2, ARCH-7.6
- 1.3 Pure code (the time rule, the profile schema, the Kyiv format) goes in `domain/market`. Profile files, HTTP and printing go in `adapters/mt5` and `entrypoints`. Add no `Protocol`: the client has one real implementation. Wiring happens only in `entrypoints/cli.py`. — skill `onion-architecture`
- 1.4 The bridge calls `initialize()` only after the wrapper has seen the terminal `RUNNING`, retries it for at most 60 s at start, and never calls it again after a loss. `initialize()` starts a terminal when none runs. — AC-34, AC-35, D-10, `mt5bridge/mt5ctl.py` `main` (`check`)
- 1.5 The bridge process never holds the password: its supervisord program sets `MT5_PASSWORD=""`, and its log lines hold only the operation, duration and result. — AC-11, 7.1
- 1.6 MT5 time quirks in the bridge: pass request times to `copy_rates_range` and `copy_ticks_range` as `datetime.fromtimestamp(t, timezone.utc)`. The returned `time` and `time_msc` are server time counted as if UTC. Cast numpy scalars with `int()` or `float()` before `json.dumps`. The container runs with `TZ=UTC`. — D-2, `deploy-ops` 2.7
- 1.7 Port 8100 is never in `ports:`; only the existing VNC port stays published. Never print `docker compose config`. — AC-2, `deploy-ops` 3.4, 4.5
- 1.8 Local tests never need MT5. They run the real bridge server in-process on `127.0.0.1:0` around a fake `MetaTrader5` module, and the client and `bt mt5` go through it. Tests that need the container carry `@pytest.mark.mt5` and use only `deploy/targets/local.env`. — `backtester/CLAUDE.md`, `backtester/INSIGHTS.md` Codebase Patterns
- 1.9 Broker strings (symbol names, server, comments, rejection texts) are printed as one line of plain text with control characters removed, as `mt5ctl.clean` does. Copy that function into `adapters/mt5`: the `app` image doesn't contain `mt5bridge/`. — 9.1
- 1.10 Times people read are `YYYY-MM-DD HH:MM:SS Kyiv` in `Europe/Kyiv`. Everything else is UTC. — AC-26, `backtester/main-spec` D-12
- 1.11 Settings: `MT5_BRIDGE_URL` (default `http://mt5:8100`), whose `host:port` is the one in the AC-18 message; and `BT_BROKERS_DIR` (default `brokers`, relative to the working directory, which is `/app` in the image).

## 2. Steps

### 2.1 [x] Server time rule and broker profile
- Covers: AC-14, AC-16, AC-17
- Files: `backtester/src/backtester/domain/market/__init__.py` (new), `backtester/src/backtester/domain/market/broker.py` (new), `backtester/src/backtester/adapters/mt5/__init__.py` (new), `backtester/src/backtester/adapters/mt5/profiles.py` (new), `backtester/pyproject.toml` (change), `backtester/uv.lock` (change), `backtester/tests/test_broker_profile.py` (new)
- Skills: onion-architecture, uv
- Do:
  - Add pinned `pydantic` and `tzdata`.
  - `domain/market/broker.py`:
    - `ServerTimeRule(zone: str, shift_hours: int)` with `to_utc(server: datetime) -> datetime` (naive server time in, aware UTC out; repeated local time → `fold=0`, skipped → shifted forward by the gap, spec 6.3), `to_server(utc) -> datetime` and `offset(utc) -> timedelta`.
    - `BrokerProfile(id, mt5_server, server_time, symbols: dict[str, str], demo_expiry: {rule, source})`, which rejects an unknown IANA zone.
  - `adapters/mt5/profiles.py`:
    - `load_profiles(dir) -> list[BrokerProfile]`, raising `ProfileError` with the file name and field on a schema failure, an unknown zone or a duplicate `mt5_server` (AC-17).
    - `find_profile(profiles, server)`, raising `ProfileError("no broker profile for server <server>")` (AC-16).
  - Hand-computed test cases:
    - `Europe/Athens`, 0: server 2026-07-01 12:00 → 09:00 UTC.
    - `America/New_York`, 7: server 2026-01-15 00:00 → 2026-01-14 22:00 UTC, and 2026-07-15 00:00 → 2026-07-14 21:00 UTC.
    - `Europe/Athens`, 0: skipped 2026-03-29 03:30 → 01:30 UTC; repeated 2026-10-25 03:30 → 00:30 UTC.
- Check: `uv run pytest -q -x --tb=short tests/test_broker_profile.py && uv run lint-imports --no-cache`

### 2.2 [x] Bridge server around the `MetaTrader5` package
- Covers: AC-1, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-35
- Files: `backtester/mt5bridge/bridge.py` (new), `backtester/tests/fake_mt5.py` (new), `backtester/tests/test_bridge.py` (new)
- Skills: python-testing-patterns
- Do:
  - Wire format: `POST /<op>` with a JSON object of arguments. The answer is `200 {"result": …}`, or an error status with `{"error": "<text>"}`: 404 for an unknown operation, 400 for a bad argument, `from is after to` or `unknown symbol: <name>`, 422 for a refused `open` or too many rows, 503 for `MT5 not connected`.
  - Operations:

    | Operation | Arguments | Result |
    |---|---|---|
    | `health` | none | `{connected, server, build}` |
    | `account` | none | `{login, server, trade_mode, margin_mode, leverage, currency}` |
    | `symbols` | `{names}` | per name `{name, known, volume_min, digits, last_tick_msc}` |
    | `bars` | `{symbol, timeframe ∈ M1…D1, from, to}` | `[[time, open, high, low, close, tick_volume, spread], …]` |
    | `ticks` | `{symbol, from, to}` | `[[time_msc, bid, ask], …]` |
    | `positions` | `{symbol?}` | `[{ticket, symbol, type, volume, magic, comment}]` |
    | `open` | `{symbol, side, volume, magic, comment}` | `{retcode, comment, order}` (filling mode from `symbol_info().filling_mode`) |
    | `close` | `{ticket}` | `{retcode, comment, order}` |

  - `Bridge(mt5, clock)` holds one `threading.Lock` around every package call (AC-4). It validates arguments by spec 9.2 before any call. It checks `trade_mode` before every `open` (AC-5, D-5) and runs `symbol_select` before `bars` and `ticks` (AC-9). For too many rows it fetches, counts, then answers `too many rows: <n> > <limit>, split the range` (AC-7).
  - Each request writes one JSON log line to stdout: `{op, ms, result}` (AC-11).
  - A `ThreadingHTTPServer` on port 8100.
  - A watchdog reports "exit" once `initialize()` has failed, or `terminal_info()` has returned `None`, for 60 s; `main()` then exits 1 (AC-10, AC-35).
  - `FakeMt5` in the tests follows the package's function names and constants. It records the time each call starts and ends, so a test can show that no two calls overlapped.
- Check: `uv run pytest -q -x --tb=short tests/test_bridge.py`

### 2.3 [x] Linux bridge client with UTC times and broker names
- Covers: AC-12, AC-13, AC-14, AC-15, AC-18, AC-19
- Files: `backtester/src/backtester/adapters/mt5/client.py` (new), `backtester/tests/conftest.py` (new), `backtester/tests/test_mt5_client.py` (new), `backtester/pyproject.toml` (change), `backtester/uv.lock` (change)
- Skills: onion-architecture, uv
- Do:
  - Add pinned `httpx`.
  - `BridgeClient(url, timeouts)`:
    - connect timeout 10 s;
    - read timeout 60 s for `bars` and `ticks`, 30 s for `open` and `close`, 10 s for the rest;
    - raises `Mt5Error` with `MT5 bridge unavailable at <host:port>` (connection refused, unresolvable host or connect timeout), `MT5 bridge timeout: <op> after <n> s`, or the bridge's `error` text.
  - `Mt5(client, profile)`:
    - `bars(symbol, tf, start_utc, end_utc) -> list[Bar]` and `ticks(...) -> list[Tick]`, which map the plain name through `profile.symbols` and convert both ways with `ServerTimeRule`;
    - `account()`, `symbols()`, `positions()`, `open()`, `close()`.
  - `Bar(time_utc, open, high, low, close, tick_volume, spread)` and `Tick(time_utc, bid, ask)` are frozen dataclasses in `domain/market/broker.py`.
  - `conftest.py` provides a `bridge` fixture: the real bridge server from 2.2, with `FakeMt5`, in a thread on `127.0.0.1:0`.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5_client.py && uv run lint-imports --no-cache`

### 2.4 [x] `bt mt5 smoke` and `bt mt5 info`
- Covers: AC-16, AC-17, AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28, AC-31, AC-32, AC-33
- Files: `backtester/src/backtester/adapters/mt5/checks.py` (new), `backtester/src/backtester/domain/market/broker.py` (change), `backtester/src/backtester/entrypoints/cli.py` (new), `backtester/pyproject.toml` (change), `backtester/brokers/metaquotes-demo.json` (new), `backtester/tests/test_bt_mt5.py` (new)
- Skills: onion-architecture
- Do:
  - `format_kyiv(utc) -> str` goes in `domain/market/broker.py`.
  - `checks.py`:
    - `market_open(mt5, symbol, sleep, monotonic) -> bool` reads `last_tick_msc` every 5 s, for up to 120 s (AC-31).
    - `smoke(mt5, symbol, now, sleep, monotonic, out) -> int` runs, in order:
      1. account;
      2. M1 bars of the last 3 days, printing the newest 10 (count 0 allowed, AC-32);
      3. ticks of the last 60 s (count only);
      4. market open (AC-23);
      5. netting check: `margin_mode` 0 with a position on the symbol (AC-33);
      6. open a buy of `volume_min` with magic `990001` and comment `bt-smoke`; a `retcode` other than 10009 gives AC-24;
      7. close ticket `order`, 3 tries, 2 s apart (AC-25).
    - `info(mt5, profile, now, …) -> int` covers AC-27 and AC-28: the measured offset is the last tick's server time minus UTC now, rounded to 30 min.
  - `cli.py`: `main(argv) -> int` uses argparse (`bt mt5 smoke [--symbol EURUSD]`, `bt mt5 info`). It reads the settings in 1.11, loads the profiles, calls `account`, picks the profile (AC-16, 6.9), runs the command and prints `Mt5Error` or `ProfileError` with exit 1. Add `[project.scripts] bt = "backtester.entrypoints.cli:main"`.
  - The profile: `id`, `mt5_server` `MetaQuotes-Demo`, rule `Europe/Athens`/0, symbols `EURUSD`, `GBPUSD` and `XAUUSD` mapped to themselves, and `demo_expiry.source` `provisional until the B0.9 spike`.
  - Tests run `main` against the `bridge` fixture with a fake clock and `sleep`. Expected lines come from the spec texts.
- Check: `uv run pytest -q -x --tb=short tests/test_bt_mt5.py && uv run lint-imports --no-cache`

### 2.5 [x] `app` image, bridge under the `mt5` supervisor, compose service
- Covers: AC-2, AC-34
- Files: `backtester/Dockerfile` (new), `backtester/.dockerignore` (new), `backtester/compose.yaml` (change), `backtester/mt5bridge/Dockerfile` (change), `backtester/mt5bridge/.dockerignore` (change), `backtester/mt5bridge/supervisord.conf` (change), `backtester/mt5bridge/mt5ctl.py` (change), `backtester/tests/test_mt5_compose.py` (change), `backtester/tests/test_mt5ctl_bridge.py` (new)
- Skills: deploy-ops
- Do:
  - `mt5ctl.py bridge`: `wait_for_terminal(is_running, sleep, poll=2)` keeps polling `terminal_running()`, then runs `os.execvp("wine", ["wine", r"C:\Python312\python.exe", r"Z:\opt\mt5\bridge.py"])`.
  - Supervisord `[program:bridge]`: `command=python3 -u /opt/mt5/mt5ctl.py bridge`, `priority=35`, `autorestart=true`, `environment=MT5_PASSWORD=""`, process-group stop and kill, output to stdout.
  - Copy `bridge.py` into the `mt5` image and allow it in its `.dockerignore`.
  - `app` image, from the `deploy-ops` TEMPLATES Dockerfile:
    - pinned uv image;
    - copies `brokers/`;
    - `WORKDIR /app`;
    - `CMD ["bt", "--help"]`.
  - Compose `app` service:
    - `profiles: [cli]`;
    - `image: backtester-app:${IMAGE_TAG:-dev}`;
    - `build: .`;
    - `init: true`;
    - `restart: "no"`;
    - environment `TZ: UTC` and `MT5_BRIDGE_URL: http://mt5:8100`;
    - `depends_on` `mt5` with `condition: service_healthy` and `restart: true`;
    - no `ports`, no `MT5_*` variables.
  - `mt5` gets `expose: ["8100"]`.
  - Update `test_mt5_compose.py`: config with `--profile cli`, services `mt5` and `app`, VNC still the only published port.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5_compose.py tests/test_mt5ctl_bridge.py && docker build -q -t backtester-app:plan-check . && docker run --rm backtester-app:plan-check bt mt5 --help`

### 2.6 [x] Spike: measure the B0.9 facts and prove the path on `local`
- Covers: AC-29, AC-30
- Files: `backtester/tests/test_mt5_bridge_container.py` (new), `backtester/brokers/metaquotes-demo.json` (change), `backtester/tests/test_broker_profile.py` (change), `backtester/INSIGHTS.md` (change)
- Skills: engineering-insights
- Do:
  - Bring up `local` (README commands).
  - The `@pytest.mark.mt5` tests:
    - `bt mt5 info` exits 0;
    - `bt mt5 smoke` exits 0 while the market is open (skipped otherwise);
    - nothing listens on host port 8100;
    - `mt5-check` stays healthy while `smoke` runs;
    - 100,000 M1 bars arrive within 10 s (7.4).
  - Measure with a one-off script outside the repo, run through `docker compose run --rm app python -`, using the client:
    - the current offset from the last tick;
    - the weekly first H1 bar over about 2 years, to get the time rule with DST;
    - the daily break in the M1 bars of the US/EU DST gap weeks for EURUSD, GBPUSD and XAUUSD (`backtester/main-spec` 8.1.3);
    - the broker names;
    - `margin_mode`.
  - Look up the demo expiry rule on the web.
  - Write the AC-29 facts and the 7.4 timings to `INSIGHTS.md`, each entry with its method or source. Update the profile to match, replacing the `provisional` source.
  - Add a test that `brokers/metaquotes-demo.json` loads and maps EURUSD, GBPUSD and XAUUSD.
- Check: `uv run pytest -q -x --tb=short tests/test_broker_profile.py && ! grep -qF 'provisional' brokers/metaquotes-demo.json && grep -F 'MetaQuotes-Demo' INSIGHTS.md`

### 2.7 [x] Algo Trading in the startup config
- Covers: AC-36
- Files: `backtester/mt5bridge/mt5ctl.py` (change), `backtester/tests/test_mt5ctl_bridge.py` (change)
- Skills: deploy-ops
- Do:
  - `startup_config` adds an `[Experts]` section with exactly `AllowLiveTrading=1`, `Enabled=1`, `AllowDllImport=0` (D-12), after the existing sections; nothing else in the file changes (`B0-mt5-terminal` D-3).
  - A unit test parses the output with `configparser` and compares the `[Experts]` section with that dict. The code and test were added while fixing R1.2; confirm they match AC-36, then run the check.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5ctl_bridge.py tests/test_mt5ctl_check.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_bridge.py` (unknown operation answered with `unknown operation: <name>`)
- AC-2 — `uv run pytest -q tests/test_mt5_compose.py` (no 8100 in `ports`); on `local`, the `mt5` test that host port 8100 is closed
- AC-3 — `uv run pytest -q tests/test_bridge.py` (`health` while not connected)
- AC-4 — `uv run pytest -q tests/test_bridge.py` (concurrent requests, no overlapping `FakeMt5` calls)
- AC-5 — `uv run pytest -q tests/test_bridge.py` (non-demo `open` and `close` refused, no `order_send` call; AC-5 covers `close` since D-5 was extended)
- AC-6 — `uv run pytest -q tests/test_bridge.py` (`MT5 not connected` for every operation but `health`)
- AC-7 — `uv run pytest -q tests/test_bridge.py` (100,001 bars and 1,000,001 ticks refused, no rows)
- AC-8 — `uv run pytest -q tests/test_bridge.py` (`unknown symbol: <name>`)
- AC-9 — `uv run pytest -q tests/test_bridge.py` (`symbol_select` before `bars` and `ticks`)
- AC-10 — `uv run pytest -q tests/test_bridge.py` (watchdog exits after 60 s on a fake clock, not at 59 s)
- AC-11 — `uv run pytest -q tests/test_bridge.py` (one JSON line per request, no password value); `uv run pytest -q tests/test_mt5ctl_bridge.py` (`MT5_PASSWORD=""` in the bridge program)
- AC-12 — `uv run pytest -q tests/test_mt5_client.py` (bars in UTC for every timeframe, in order)
- AC-13 — `uv run pytest -q tests/test_mt5_client.py` (ticks in UTC to the ms, in order)
- AC-14 — `uv run pytest -q tests/test_broker_profile.py tests/test_mt5_client.py`
- AC-15 — `uv run pytest -q tests/test_mt5_client.py` (`EURUSD` sent as the profile's broker name)
- AC-16 — `uv run pytest -q tests/test_bt_mt5.py` (exit 1, `no broker profile for server <server>`)
- AC-17 — `uv run pytest -q tests/test_broker_profile.py tests/test_bt_mt5.py`
- AC-18 — `uv run pytest -q tests/test_mt5_client.py` (closed port → `MT5 bridge unavailable at <host:port>`; connect timeout 10 s)
- AC-19 — `uv run pytest -q tests/test_mt5_client.py` (silent server → `MT5 bridge timeout: <op> after <n> s`; per-operation timeouts)
- AC-20 — `uv run pytest -q tests/test_bt_mt5.py`; on `local` with the market open: `uv run pytest -m mt5 tests/test_mt5_bridge_container.py`
- AC-21 — `uv run pytest -q tests/test_bt_mt5.py` (magic `990001`, comment `bt-smoke`)
- AC-22 — `uv run pytest -q tests/test_bt_mt5.py` (other positions unchanged)
- AC-23 — `uv run pytest -q tests/test_bt_mt5.py` (closed market → message, exit 1, no `order_send`)
- AC-24 — `uv run pytest -q tests/test_bt_mt5.py`
- AC-25 — `uv run pytest -q tests/test_bt_mt5.py` (3 tries 2 s apart on the fake clock, `position <ticket> left open`)
- AC-26 — `uv run pytest -q tests/test_bt_mt5.py` (summer and winter UTC times printed in Kyiv)
- AC-27 — `uv run pytest -q tests/test_bt_mt5.py`; on `local`: `bt mt5 info` exits 0
- AC-28 — `uv run pytest -q tests/test_bt_mt5.py` (mismatch message and exit 1; no check while closed)
- AC-29 — `grep -F 'MetaQuotes-Demo' INSIGHTS.md`; read that each AC-29 fact has an entry with its method or source
- AC-30 — `uv run pytest -q tests/test_broker_profile.py`; compare the profile with the AC-29 entries
- AC-31 — `uv run pytest -q tests/test_bt_mt5.py` (changing tick → open; no change for 120 s → closed; read every 5 s)
- AC-32 — `uv run pytest -q tests/test_bt_mt5.py` (no bars and no ticks → count 0, next step runs)
- AC-33 — `uv run pytest -q tests/test_bt_mt5.py` (netting with a position → message, exit 1, no `order_send`)
- AC-34 — `uv run pytest -q tests/test_mt5ctl_bridge.py` (no start of Wine Python until the terminal reports `RUNNING`)
- AC-35 — `uv run pytest -q tests/test_bridge.py` (after a loss: `MT5 not connected`, no second `initialize()`)
- AC-36 — `uv run pytest -q tests/test_mt5ctl_bridge.py` (`startup_config` has `[Experts]` exactly `AllowLiveTrading=1`, `Enabled=1`, `AllowDllImport=0`)

## 4. Open findings

- [ ] R1.1 requirement: AC-20 not shown on a real terminal: `bt mt5 smoke` has not yet opened and closed a demo order with the market open (closing `opened["order"]` assumes the order ticket is the position ticket) — `backtester/tests/test_mt5_bridge_container.py` `test_smoke_while_market_open_and_mt5_stays_healthy`, `backtester/src/backtester/adapters/mt5/checks.py` `smoke`
- [x] R1.2 spec: turning on Algo Trading (`[Experts] AllowLiveTrading=1, Enabled=1, AllowDllImport=0` in the startup config, founder 2026-12-06 in session) is in no AC or decision of the spec — `backtester/mt5bridge/mt5ctl.py` `startup_config` — resolved: spec D-12 and AC-36
- [x] R1.3 spec: 7.4 asks for a 100,000-bar M1 request within 10 s, but the terminal holds only about 71k M1 bars; the test times the largest available request (71,063 bars in 0.42 s) — `backtester/tests/test_mt5_bridge_container.py` `test_largest_m1_request_within_10_s` — resolved: spec 7.4 now asks for the largest M1 request the terminal serves
