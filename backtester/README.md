# backtester

The backtesting project of Trading Assistant v2. It holds the four layer packages in `src/backtester/` and the import-linter `layers` contract between them (B0.8, ARCH-4.1), `check.sh`, which runs all checks without MT5, the `mt5` service (the MT5 terminal running headless under Wine and logged in to a demo account, B0.1, B0.2) with the bridge to it (B0.3), the broker profiles (B0.9), the `bt` command line in the `app` service (B0.4), the `api` service with the health endpoint, two spike MT5 endpoints and MCP (B0.6, B0.7), and the deploy and ops scripts (B0.7). The planned features are in `docs/roadmap-backtester.md`.

- API (`api` service, port 8000 in the container, published on `127.0.0.1:${API_PORT}`; B0-deploy-skeleton):
  - `GET /api/v1/health`: 200 `{"status": "ok", "version": "<app image tag>", "mt5": {"connected": true, "server", "build", "mode": "demo"}}` while the bridge answers, the terminal is connected and the account is demo; otherwise 503 `{"status": "degraded", "version", "reason"}` with `bridge unavailable` (no answer within 5 s), `terminal not connected` or `not a demo account` (AC-20, AC-21, D-4). The `api` health check uses it, so `deploy.sh` waits for the bridge (AC-22).
  - `GET /api/v1/mt5/account`: `{login, server, trade_mode, margin_mode, leverage, currency}`, modes as names (`demo`/`contest`/`real`, `netting`/`exchange`/`hedging`) (AC-28, D-6).
  - `GET /api/v1/mt5/price?symbol=<plain symbol>`: `{"symbol", "close", "time"}` of the newest M1 bar of the last 7 days, time in UTC ISO 8601 (AC-26, D-6). A symbol that is not a plain symbol of the broker profile gets 422 `unknown symbol: <symbol>` with no bridge call (AC-27); no bar gives 404 `no bars in the last 7 days for <symbol>`.
  - Bridge errors on both MT5 endpoints: 503 `{"detail": "MT5 bridge unavailable"}` when the bridge doesn't answer, otherwise 503 with the bridge's cleaned error text (AC-31). The two endpoints are spikes; B4 may replace them (D-5).
  - `/mcp`: MCP over Streamable HTTP, stateless, with the read-only tools `get_price(symbol)` and `account_info()` (AC-25). Each tool makes one request to the matching REST endpoint at `API_SELF_URL` and returns its JSON; a non-2xx answer becomes a tool error whose text is the REST `detail` (AC-30, D-5). Extra arguments are refused. Through a tunnel: `claude mcp add --transport http backtester http://127.0.0.1:8000/mcp`.
  - Logs: one JSON line per request on stdout, `{"time", "method", "path", "status", "ms"}` (AC-24); uvicorn's and the libraries' own lines are JSON on stderr (spec 7.4).
- Env vars: in `deploy/targets/<target>.env` (copy `<target>.env.example`, `chmod 600`). The scripts read it as `KEY=VALUE` lines, never as shell code, refuse a value with a control character and never print a secret (9.3, AC-18):
  - `DOCKER_CONTEXT`: the Docker context; `default` for `local`, required for any other target. `deploy.sh` creates it with host `ssh://$SSH_TARGET` when it is missing (AC-5).
  - `SSH_TARGET`: an alias in `~/.ssh/config` (host, user `trading`, key); required for any target but `local`.
  - `API_PORT`: the host port of the API on `127.0.0.1`, default 8000 (AC-23). `WAIT_TIMEOUT`: seconds `deploy.sh` waits for healthy services, default 300.
  - `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`: the demo account the terminal logs in to. All three are required; `docker compose` refuses to start and names any that is missing or empty (B0-mt5-terminal AC-8, AC-4). `local` and `server` use different demo accounts (B0-mt5-terminal D-5).
- Env vars of `bt` and `api` (set by `compose.yaml` or the image, not in the target file): `MT5_BRIDGE_URL`, default `http://mt5:8100`; `BT_BROKERS_DIR`, default `brokers` (relative to the working directory, `/app` in the image); `APP_VERSION`, the app image tag, set at build; `API_SELF_URL`, where the MCP tools reach the REST API, default `http://127.0.0.1:8000`.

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
- Errors come back as `{"error": "<text>"}`: `MT5 not connected` for every operation but `health` (AC-6), `unknown symbol: <name>` (AC-8), `too many rows: <n> > <limit>, split the range` above 100,000 bars or 1,000,000 ticks (AC-7), `not a demo account, no order placed` for `open` and `close` on a non-demo account (AC-5, D-5).
- One lock serialises every `MetaTrader5` call (AC-4, D-9). The bridge never holds the password and logs one JSON line per request: operation, duration, result (AC-11). It exits when the terminal is gone for 60 s and the supervisor restarts it; it never starts a terminal itself (AC-10, AC-35).
- The bridge speaks raw server times and broker symbol names. `adapters/mt5/client.py` converts times to UTC and plain names to broker names through the broker profile (AC-12 to AC-15, D-2).
- A broker profile is `brokers/<id>.json`: `id`, `mt5_server`, `server_time` `{zone, shift_hours}` (server time = wall time in the IANA zone plus `shift_hours`), `symbols` (plain → broker name) and `demo_expiry` `{rule, source}` (D-3, D-4). `bt` picks the one whose `mt5_server` is the account's server and exits 1 with `no broker profile for server <server>` if none matches; a broken file or a duplicate server stops it naming the file (AC-16, AC-17). The only one is `metaquotes-demo.json` (`Europe/Athens`, 0; facts and sources in `INSIGHTS.md`).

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

- `./deploy.sh <target>`: deploys and exits with `status.sh`'s code (AC-1). Every service runs the `current` tag of its image: `backtester-app:<commit short SHA>` (`api` and `app`) and `backtester-mt5:<tree hash of mt5bridge/>` (AC-9, D-2). A tag already on the target is reused, so a commit that doesn't touch `mt5bridge/` leaves the `mt5` container running (AC-10); an unchanged deploy takes about 3 s on `local`. Any target but `local` refuses uncommitted changes (`working tree not clean`); `local` deploys them as `<tag>-dirty` for the image whose files changed (AC-7, AC-8, D-9). It exits 1 with `cannot reach Docker on <target>` when the daemon doesn't answer within 60 s (AC-6). When a service isn't healthy within `WAIT_TIMEOUT`, it prints `compose ps` and the last 100 log lines of each unhealthy service, leaves the containers running and exits 1 (AC-12). After a good deploy it keeps the 3 newest tags of each image, never one a container uses, and removes the project's untagged images (AC-11).
- `./status.sh <target>`: `images: app <tag> mt5 <tag>`, one line per service `<service> <state> <health> started <YYYY-MM-DD HH:MM:SS Kyiv>`, `health: <body of GET /api/v1/health>`, and `disk:` lines for each `backtester_*` volume and for `/` (AC-13). Exit 0 only when `mt5` and `api` are running and healthy (AC-14).
- `./logs.sh <target> [service] [--since <duration>]`: the last 200 lines, then follows (AC-15).
- `./stop.sh <target>`: `compose stop`, then stops any other running container of the project, such as a `bt` run; removes no container or volume (AC-16).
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
- `bt` runs on the deployed `backtester-app:current` image: `docker --context <DOCKER_CONTEXT> compose --env-file deploy/targets/<target>.env run --rm -T app bt mt5 <command>` (ARCH-6.9); on `local` the context is `default`.
- Prove the path: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 smoke [--symbol EURUSD]`. It prints the account, the newest 10 of the last 3 days' M1 bars and the count of the last 60 s of ticks, waits up to 120 s for a new tick, then opens and closes a buy of the minimum volume with magic `990001` and comment `bt-smoke`, and exits 0 (AC-20, AC-21). It closes only its own position (AC-22) and exits 1 when the market is closed, a netting account already holds the symbol, the order is rejected, or the close fails 3 times (`position <ticket> left open`) (AC-23 to AC-25, AC-33). Times are printed in Kyiv time (AC-26).
- Check the broker profile: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 info`. It prints the account, each profile symbol with its broker name, and compares the server time measured from a new tick with the profile's rule; a mismatch exits 1 (AC-27, AC-28).
- History depth: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth`. It prints one line per profile symbol and timeframe (M1, M5, H1, H4, D1): the oldest and newest bar in Kyiv time, the bar count, the gap count and the longest gap in hours. A gap is a break of more than 3 h that another profile symbol trades through (B0-data-sources AC-1 to AC-6). Run it twice after a start; a full read takes 6–9 min. Data sources and manual fetch steps: `../docs/guides/data-sources.md`.
- Container tests: `uv run pytest -m mt5`. They need `deploy/targets/local.env`, take a few minutes, and delete and recreate the `backtester_mt5-terminal` volume. `tests/test_mt5_bridge_container.py` keeps the volume and places one demo order through `smoke`; it skips that test while the market is closed. `tests/test_deploy_local.py` runs `./deploy.sh local` several times, stops `backtester-mt5` once and deploys again.
- Script tests run `deploy.sh`, the ops scripts and `bootstrap.sh` in a git copy of the project with a fake `docker` and `ssh` (`tests/bin/`, `tests/scripts.py`), never against real Docker or the server.

Never print `docker compose config`: it shows the password.
