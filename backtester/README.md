# backtester

The backtesting project of Trading Assistant v2. It holds the four empty layer packages in `src/backtester/`, the import-linter `layers` contract between them (B0.8, ARCH-4.1), `check.sh`, which runs all checks without MT5, and the `mt5` service: the MT5 terminal running headless under Wine and logged in to a demo account (B0.1, B0.2). The planned features are in `docs/roadmap-backtester.md`.

- API: none yet.
- Env vars: in `deploy/targets/<target>.env` (copy `local.env.example`, `chmod 600`):
  - `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`: the demo account the terminal logs in to. All three are required; `docker compose` refuses to start `mt5` and names any that is missing or empty (B0-mt5-terminal AC-8). `local` and `server` use different demo accounts (B0-mt5-terminal D-5).
  - `IMAGE_TAG`: optional image tag, default `dev`.

## The `mt5` service

```mermaid
flowchart LR
  env["deploy/targets/local.env"] -->|MT5_* via compose environment| sup
  subgraph c["container backtester-mt5"]
    sup["supervisord"] --> xvfb["Xvfb :99"]
    sup --> vnc["x11vnc :5900"]
    sup --> launch["mt5ctl.py launch"]
    sup --> journal["mt5ctl.py journal"]
    launch -->|"/run/mt5/startup.ini (tmpfs, 0600, deleted after login)"| term["terminal64.exe /portable (Wine)"]
    check["mt5-check (health check)"] --> probe["probe.py (Windows Python, MetaTrader5)"]
    probe --> term
  end
  term --- vol[("volume mt5-terminal: the terminal's portable folder")]
```

- Image `backtester-mt5:<tag>` from `mt5bridge/`: Debian 13, WineHQ staging (stable can't run MT5 build 6380), Windows Python 3.12 with `MetaTrader5`, and the terminal installed at build time by the generic MetaQuotes installer (B0-mt5-terminal D-1, D-2, D-4).
- The terminal logs in by itself from a startup config written before each start and deleted once it is logged in or after 180 s (D-3). The password is kept only in the container's environment and the terminal's own account store (AC-9).
- The startup config also sets `[Charts] MaxBars=11000000` (`mt5ctl.py` `MAX_BARS`). That limit caps the bars the terminal serves per symbol and timeframe, and the default of 100,000 holds only about 3 months of M1 (B0-data-sources AC-7, D-5). Full depth costs about 2.5 GiB of memory in `mt5` while it is read.
- The volume `mt5-terminal` holds only the terminal's folder (program, data, its own updates). Wine, Windows Python and `MetaTrader5` come from the image, so a rebuilt image reaches an existing volume (D-6).
- `mt5-check` is the health check. It exits 0 with `logged in: login=<login> server=<server> mode=demo build=<build>`, or 1 with `MT5 not logged in: <last journal line>`, `not a demo account` or `wrong account: login=<login>, expected <MT5_LOGIN>` (AC-2 to AC-4, AC-12). A failure is also written to the container's log.
- When the terminal exits, the supervisor restarts it in the same container (AC-7). When a program fails for good, the container exits and Docker restarts it.
- `container_name` blocks a second `mt5` container on one Docker host (AC-11). The only published port is debug VNC on `127.0.0.1:5900` (AC-10).
- The container log shows the supervisor's output and the terminal journal as UTF-8 lines.

## Commands

Until `B0-deploy-skeleton` adds `deploy.sh` and the ops scripts, run plain `docker compose` from `backtester/`:

- Start: `docker compose --env-file deploy/targets/local.env up -d --build --wait`
- Status: `docker compose --env-file deploy/targets/local.env ps` · `docker exec backtester-mt5 mt5-check`
- Logs: `docker logs -f backtester-mt5`
- Stop (keeps the volume): `docker compose --env-file deploy/targets/local.env stop`
- Look at the terminal: `vncviewer 127.0.0.1:5900` or `remmina -c vnc://127.0.0.1:5900` locally, through `ssh -L 5900:127.0.0.1:5900` on the server.
- History depth: `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth`. It prints one line per profile symbol and timeframe (M1, M5, H1, H4, D1): the oldest and newest bar in Kyiv time, the bar count, the gap count and the longest gap in hours. A gap is a break of more than 3 h that another profile symbol trades through (B0-data-sources AC-1 to AC-6). Run it twice after a start; a full read takes 6–9 min. Data sources and manual fetch steps: `../docs/guides/data-sources.md`.
- Container tests: `uv run pytest -m mt5`. They need `deploy/targets/local.env`, take about 2 minutes, and delete and recreate the `backtester_mt5-terminal` volume.

Never print `docker compose config`: it shows the password.
