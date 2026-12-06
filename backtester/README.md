# backtester

The backtesting project of Trading Assistant v2. It holds the four layer packages in `src/backtester/` and the import-linter `layers` contract between them (B0.8, ARCH-4.1), `check.sh`, which runs all checks without MT5, the `mt5` service (the MT5 terminal running headless under Wine and logged in to a demo account, B0.1, B0.2) with the bridge to it (B0.3), the broker profiles (B0.9), and the `bt` command line in the `app` service (B0.4). The planned features are in `docs/roadmap-backtester.md`.

- API: none yet.
- Env vars: in `deploy/targets/<target>.env` (copy `local.env.example`, `chmod 600`):
  - `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`: the demo account the terminal logs in to. All three are required; `docker compose` refuses to start `mt5` and names any that is missing or empty (B0-mt5-terminal AC-8). `local` and `server` use different demo accounts (B0-mt5-terminal D-5).
  - `IMAGE_TAG`: optional image tag, default `dev`.
- Env vars of `bt` (set by `compose.yaml`, not in the target file): `MT5_BRIDGE_URL`, default `http://mt5:8100`; `BT_BROKERS_DIR`, default `brokers` (relative to the working directory, `/app` in the image).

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
```

- Image `backtester-mt5:<tag>` from `mt5bridge/`: Debian 13, WineHQ staging (stable can't run MT5 build 6380), Windows Python 3.12 with `MetaTrader5`, and the terminal installed at build time by the generic MetaQuotes installer (B0-mt5-terminal D-1, D-2, D-4).
- The terminal logs in by itself from a startup config written before each start and deleted once it is logged in or after 180 s (D-3). The password is kept only in the container's environment and the terminal's own account store (AC-9).
- The startup config also turns on Algo Trading with DLL imports off (`[Experts]` `AllowLiveTrading=1`, `Enabled=1`, `AllowDllImport=0`); without it every bridge order fails with retcode 10027 (B0-mt5-bridge AC-36, D-12).
- The startup config also sets `[Charts] MaxBars=11000000` (`mt5ctl.py` `MAX_BARS`). That limit caps the bars the terminal serves per symbol and timeframe, and the default of 100,000 holds only about 3 months of M1 (B0-data-sources AC-7, D-5). Full depth costs about 2.5 GiB of memory in `mt5` while it is read.
- The volume `mt5-terminal` holds only the terminal's folder (program, data, its own updates). Wine, Windows Python and `MetaTrader5` come from the image, so a rebuilt image reaches an existing volume (D-6).
- `mt5-check` is the health check. It exits 0 with `logged in: login=<login> server=<server> mode=demo build=<build>`, or 1 with `MT5 not logged in: <last journal line>`, `not a demo account` or `wrong account: login=<login>, expected <MT5_LOGIN>` (AC-2 to AC-4, AC-12). A failure is also written to the container's log.
- When the terminal exits, the supervisor restarts it in the same container (AC-7). When a program fails for good, the container exits and Docker restarts it.
- `container_name` blocks a second `mt5` container on one Docker host (AC-11). The only published port is debug VNC on `127.0.0.1:5900` (AC-10).
- The container log shows the supervisor's output and the terminal journal as UTF-8 lines.

## The bridge and broker profiles

- `mt5bridge/bridge.py` runs in Windows Python in the `mt5` container, started by `mt5ctl.py bridge` once the supervisor reports the terminal running (B0-mt5-bridge AC-34, D-10). It answers `POST /<op>` on port 8100 of the compose network only, never published (AC-2). The operations are `health`, `account`, `symbols`, `bars`, `ticks`, `positions`, `open` and `close`; any other is refused (AC-1).
- Errors come back as `{"error": "<text>"}`: `MT5 not connected` for every operation but `health` (AC-6), `unknown symbol: <name>` (AC-8), `too many rows: <n> > <limit>, split the range` above 100,000 bars or 1,000,000 ticks (AC-7), `not a demo account, no order placed` for `open` and `close` on a non-demo account (AC-5, D-5).
- One lock serialises every `MetaTrader5` call (AC-4, D-9). The bridge never holds the password and logs one JSON line per request: operation, duration, result (AC-11). It exits when the terminal is gone for 60 s and the supervisor restarts it; it never starts a terminal itself (AC-10, AC-35).
- The bridge speaks raw server times and broker symbol names. `adapters/mt5/client.py` converts times to UTC and plain names to broker names through the broker profile (AC-12 to AC-15, D-2).
- A broker profile is `brokers/<id>.json`: `id`, `mt5_server`, `server_time` `{zone, shift_hours}` (server time = wall time in the IANA zone plus `shift_hours`), `symbols` (plain → broker name) and `demo_expiry` `{rule, source}` (D-3, D-4). `bt` picks the one whose `mt5_server` is the account's server and exits 1 with `no broker profile for server <server>` if none matches; a broken file or a duplicate server stops it naming the file (AC-16, AC-17). The only one is `metaquotes-demo.json` (`Europe/Athens`, 0; facts and sources in `INSIGHTS.md`).

## Commands

Until `B0-deploy-skeleton` adds `deploy.sh` and the ops scripts, run plain `docker compose` from `backtester/`:

- Start: `docker compose --env-file deploy/targets/local.env up -d --build --wait`
- Status: `docker compose --env-file deploy/targets/local.env ps` · `docker exec backtester-mt5 mt5-check`
- Logs: `docker logs -f backtester-mt5`
- Stop (keeps the volume): `docker compose --env-file deploy/targets/local.env stop`
- Look at the terminal: `vncviewer 127.0.0.1:5900` or `remmina -c vnc://127.0.0.1:5900` locally, through `ssh -L 5900:127.0.0.1:5900` on the server.
- Prove the path: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 smoke [--symbol EURUSD]`. It prints the account, the newest 10 of the last 3 days' M1 bars and the count of the last 60 s of ticks, waits up to 120 s for a new tick, then opens and closes a buy of the minimum volume with magic `990001` and comment `bt-smoke`, and exits 0 (AC-20, AC-21). It closes only its own position (AC-22) and exits 1 when the market is closed, a netting account already holds the symbol, the order is rejected, or the close fails 3 times (`position <ticket> left open`) (AC-23 to AC-25, AC-33). Times are printed in Kyiv time (AC-26).
- Check the broker profile: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 info`. It prints the account, each profile symbol with its broker name, and compares the server time measured from a new tick with the profile's rule; a mismatch exits 1 (AC-27, AC-28).
- History depth: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth`. It prints one line per profile symbol and timeframe (M1, M5, H1, H4, D1): the oldest and newest bar in Kyiv time, the bar count, the gap count and the longest gap in hours. A gap is a break of more than 3 h that another profile symbol trades through (B0-data-sources AC-1 to AC-6). Run it twice after a start; a full read takes 6–9 min. Data sources and manual fetch steps: `../docs/guides/data-sources.md`.
- Container tests: `uv run pytest -m mt5`. They need `deploy/targets/local.env`, take about 2 minutes, and delete and recreate the `backtester_mt5-terminal` volume. `tests/test_mt5_bridge_container.py` keeps the volume and places one demo order through `smoke`; it skips that test while the market is closed.

Never print `docker compose config`: it shows the password.
