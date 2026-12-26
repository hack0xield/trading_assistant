# B0: Deploy skeleton, health endpoint and minimal MCP

- Status: done
- Stage: `B0.7`, `B0.6` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Supersedes: —
- Changed later: `B1-walking-skeleton` (2026-12-07, after this spec was done): D-1 changes AC-13; each changed item says how.
- Changed later: `B4-mcp` (2026-12-13, after this spec was done): AC-25–AC-31
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 1.4, 3.9, 6.11, 7.5, D-7

## 1. Problem and motivation

- 1.1 The `mt5` service and the bridge run only on `local`, started by hand with `docker compose` (`backtester/README.md`). B0 is done only when its "Done when" holds on the server (ARCH-2.5), and there is no `deploy.sh`, ops script, server target file or health endpoint yet (ARCH-6.1–6.7).
- 1.2 Every later block deploys through these scripts first (`backtester/main-spec` D-3, block 6 needs block 5). A deploy that passes while the bridge does not yet answer would hide the failure `backtester/INSIGHTS.md` Open Questions describes.
- 1.3 The assistant will reach `backtester` only through MCP (ARCH-1.3). B0.6 proves early that a Claude client can call MCP tools served by `backtester`, before B4 builds the real tool set.
- 1.4 The server exists: a Vultr cloud instance with Ubuntu 26.04, x86_64, 2 vCPU, 3.3 GiB RAM, 8 GB swap, 120 GB disk, Docker 29.7.2 with Compose v5.5, clock synced, user `trading` with sudo and the `docker` group, SSH alias `vultr-trading-app` (checked read-only, 2026-12-07). It still accepts SSH passwords and allows 8083/tcp from anywhere, a v1 leftover with nothing listening. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): a new instance in London replaced this one, with Ubuntu 26.04 LTS, 4 vCPU, 8192 MB RAM (the system sees 7418 MiB), 180 GB NVMe and 6 TB transfer a month; same user and SSH alias, key login only.*

## 2. Goals

- 2.1 `./deploy.sh <target>`, `./status.sh <target>`, `./logs.sh <target>` and `./stop.sh <target>` in `backtester/`, for `local` and `server` (ARCH-6.1–6.7, `deploy-ops`).
- 2.2 A long-running `api` service from the `app` image: FastAPI with `GET /api/v1/health`, two spike REST endpoints and an MCP endpoint at `/mcp` with the tools `get_price` and `account_info` (D-1, D-5).
- 2.3 `deploy/bootstrap.sh server`, which hardens the existing server and is safe to run again (ARCH-6.8, D-7).
- 2.4 The terminal shuts down cleanly on stop (D-8), closing the open question `B0-mt5-bridge` 3.5 handed to this spec.
- 2.5 The stage's "Done when" holds on the server: `./deploy.sh server`, then `bt mt5 smoke` there (AC-32).

## 3. Non-goals

- 3.1 Calling the MCP tools from OpenClaw — OpenClaw is installed in A0.1; this spec proves the tools from Claude Code (AC-29), and A1.2 connects the assistant.
- 3.2 Volumes for the price cache, SQLite and runs (ARCH-6.6) — no B0 code writes them; the B1 spec that first writes each one adds it.
- 3.3 Rollback with `--ref <sha>` (`deploy-ops` 6.3) — the last 3 images stay on the host (AC-11), so it can be added later without a format change.
- 3.4 Backups (B1.30) — nothing but the terminal's own folder exists yet, and the broker can serve it again.
- 3.5 Access over Tailscale or from the internet, run links for others (ARCH-5.4) and phone access (B2.10) — decided by the B2 spec that serves the web UI (D-3).
- 3.6 Serving the web UI — B2.
- 3.7 Monitoring and alerting (B5.4) — `status.sh` shows health and disk use for now.
- 3.8 `worker` and `live` services — B4 and B3 (`backtester/main-spec` 4.2.1).
- 3.9 Resizing the server — 3.3 GiB is enough for B0; it is resized to at least 8 GB before `B1-market-data`, since full-depth reads peaked at 2.5 GiB in `mt5` and 1.8 GiB in `app` (`backtester/INSIGHTS.md`) (7.5). *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): resized to 8192 MB (1.4).*
- 3.10 A RoboForex account — the account offered for the server was on `Roboforex-ECN`, not confirmed demo; the server uses a second `MetaQuotes-Demo` account instead, so no new broker profile (founder, 2026-12-07).
- 3.11 Two deploys to one target at the same time — one admin; no lock.
- 3.12 The final REST and MCP tool set (B4.1, B4.5) — the two spike endpoints and tools may be replaced by B4 (D-5).

## 4. User stories

- 4.1 As the admin, I run `./deploy.sh server` from my laptop and get exit 0 only when the terminal is logged in and the API answers through the bridge, so that a broken release never looks deployed.
- 4.2 As the admin, I open an SSH tunnel to the server and add its MCP endpoint to Claude Code, so that Claude reads a price and the demo account from the server.

## 5. Acceptance criteria

### Deploy

- **AC-1** WHEN `./deploy.sh <target>` runs for `local` or `server` and every service becomes healthy within `WAIT_TIMEOUT` seconds of the target file (default 300 **[P]**), `deploy.sh` shall build the images on that target's Docker daemon, start `mt5` and `api`, print the output of `status.sh` and exit 0. (covers `B0.7`)
- **AC-2** IF `deploy/targets/<target>.env` does not exist, THEN `deploy.sh` shall exit 1 with `missing deploy/targets/<target>.env (copy deploy/targets/<target>.env.example)` and run no `docker` command. (covers `B0.7`)
- **AC-3** IF the target file is readable by anyone but its owner, THEN `deploy.sh` shall exit 1 with `deploy/targets/<target>.env must be chmod 600` **[P]** and run no `docker` command. (covers `B0.7`)
- **AC-4** IF a variable that a service lists in `environment:` is missing or empty in the target file, THEN `deploy.sh` shall exit non-zero with a message naming the variable and start no container. (covers `B0.7`)
- **AC-5** WHERE the target is not `local`, WHEN the Docker context named by the target file's `DOCKER_CONTEXT` does not exist, `deploy.sh` shall create it with host `ssh://<SSH_TARGET>` and continue. (covers `B0.7`)
- **AC-6** IF the target's Docker daemon does not answer, THEN `deploy.sh` shall exit 1 with `cannot reach Docker on <target>` and build nothing. (covers `B0.7`)
- **AC-7** WHERE the target is not `local`, IF the git working tree has uncommitted changes, THEN `deploy.sh` shall exit 1 with `working tree not clean` and build nothing (D-9). (covers `B0.7`)
- **AC-8** WHERE the target is `local`, WHEN the git working tree has uncommitted changes, `deploy.sh` shall add `-dirty` to the tag of each image whose files changed and print `deploying uncommitted changes as <tag>` (D-9). (covers `B0.7`)
- **AC-9** WHEN `deploy.sh` builds the images, it shall tag the `app` image, which `api` and `app` share, with the commit's short SHA, and the `mt5` image with the short git tree hash of `backtester/mt5bridge/` (D-2). (covers `B0.7`)
- **AC-10** WHILE `mt5` is running, WHEN `deploy.sh` deploys a commit that changes no file in `backtester/mt5bridge/`, `deploy.sh` shall leave the `mt5` container running with the same container ID and start time (D-2). (covers `B0.7`)
- **AC-11** WHEN a deploy succeeds, `deploy.sh` shall delete this project's images beyond the 3 newest tags of each image, never one a container uses. (covers `B0.7`)
- **AC-12** IF a service is not healthy within `WAIT_TIMEOUT`, THEN `deploy.sh` shall print `compose ps` and the last 100 log lines of each unhealthy service, leave the containers running and exit 1. (covers `B0.7`)

### Ops scripts

- **AC-13** WHEN `./status.sh <target>` runs, it shall print the `app` and `mt5` image tags in use, each service's state and health, the body of `GET /api/v1/health`, each container's last start time in Kyiv time (`backtester/main-spec` D-12), and the disk use of each project volume and of `/`. (covers `B0.7`) *Changed after this spec was done, by `B1-walking-skeleton` AC-45 (D-1), 2026-12-07: `status.sh` shows the container start times in the time zone of the machine `status.sh` runs on with the UTC offset (`YYYY-MM-DD HH:MM[:SS] ±HH:MM`) instead of Kyiv.*
- **AC-14** WHEN `./status.sh <target>` finishes, it shall exit 0 if every long-running service is healthy and 1 otherwise. (covers `B0.7`)
- **AC-15** WHEN `./logs.sh <target> [service] [--since <duration>]` runs, it shall print the last 200 log lines of that service, or of all services, from `--since` if given, and follow new lines. (covers `B0.7`)
- **AC-16** WHEN `./stop.sh <target>` runs, it shall stop every container of the project and remove no volume. (covers `B0.7`)
- **AC-17** The four scripts shall print each `docker` command to stderr before running it. (covers `B0.7`)
- **AC-18** IF the target file holds `MT5_PASSWORD`, THEN no output of the four scripts or of `bootstrap.sh` shall contain its value. (covers `B0.7`)
- **AC-19** The repo shall hold `deploy/targets/server.env.example` and `deploy/targets/local.env.example`, each naming every variable the scripts and services read, with secrets left empty. (covers `B0.7`)

### Health endpoint

- **AC-20** WHILE the bridge answers `health` with the terminal connected and `account` with trade mode demo, `GET /api/v1/health` shall return 200 with `{"status": "ok", "version": "<app image tag>", "mt5": {"connected": true, "server": "<server>", "build": <build>, "mode": "demo"}}` (D-4). (covers `B0.7`)
- **AC-21** IF the bridge does not answer within 5 s **[P]**, the terminal is not connected, or the account is not demo, THEN `GET /api/v1/health` shall return 503 with `"status": "degraded"` and `"reason"` set to `bridge unavailable`, `terminal not connected` or `not a demo account` (D-4). (covers `B0.7`)
- **AC-22** The `api` service's Docker health check shall pass only while `GET /api/v1/health` returns 200, so `deploy.sh` waits for the bridge (D-4). (covers `B0.7`)
- **AC-23** The `api` service shall publish only its HTTP port (`API_PORT`, default 8000 **[P]**), bound to `127.0.0.1` on every target (D-3). (covers `B0.7`)
- **AC-24** WHEN `api` answers a request, it shall write one JSON line to stdout with the UTC time, method, path, status code and duration in milliseconds (`backtester/main-spec` 4.8.1). (covers `B0.7`)

### MCP

- **AC-25** WHEN an MCP client lists the tools of `/mcp` over Streamable HTTP, the MCP endpoint shall return exactly `get_price` and `account_info`, each with a description and an input schema (D-5). (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` AC-1 (D-5), 2026-12-13: `/mcp` lists the B4 tool set instead; `get_price` and `account_info` are gone.*
- **AC-26** WHEN `get_price` is called with a plain symbol from the broker profile, the MCP endpoint shall return the symbol, the close of the newest M1 bar in the last 7 days **[P]** and that bar's open time in UTC as ISO 8601 (D-6). (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` D-5, 2026-12-13: `get_price` is no longer an MCP tool; `GET /api/v1/mt5/price` stays.*
- **AC-27** IF `get_price` gets a symbol that is not a plain symbol of the broker profile, THEN the MCP endpoint shall return the tool error `unknown symbol: <symbol>` and make no bridge call. (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` D-5, 2026-12-13: `get_price` is no longer an MCP tool.*
- **AC-28** WHEN `account_info` is called, the MCP endpoint shall return the account's login, server, trade mode (`demo`, `contest` or `real`), margin mode (`netting`, `exchange` or `hedging`), leverage and currency (D-6). (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` D-5, 2026-12-13: `account_info` is no longer an MCP tool; `GET /api/v1/mt5/account` stays.*
- **AC-29** WHEN the admin adds `http://127.0.0.1:8000/mcp` to Claude Code through an SSH tunnel to the server and asks for the EURUSD price, Claude Code shall call `get_price` and show a bar from the server. (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` AC-29, 2026-12-13: the server check now runs a backtest through `run_backtest` instead of reading a price.*
- **AC-30** WHEN an MCP tool is called, the MCP endpoint shall get its data by one HTTP request to `GET /api/v1/mt5/price?symbol=<symbol>` or `GET /api/v1/mt5/account`, never from the bridge client directly (D-5). (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` D-1, 2026-12-13: each B4 tool calls its own endpoint of the public API (`B4-mcp` 5.1).*
- **AC-31** IF the bridge is unavailable, THEN `GET /api/v1/mt5/price` and `GET /api/v1/mt5/account` shall return 503 with `{"detail": "MT5 bridge unavailable"}`, and the MCP tools shall return that text as a tool error. (covers `B0.6`) *Changed after this spec was done, by `B4-mcp` D-5, 2026-12-13: the REST part stands; no MCP tool calls these endpoints now.*

### Server and terminal

- **AC-32** WHILE the market of EURUSD is open, WHEN `./deploy.sh server` has exited 0, `docker --context server compose --env-file deploy/targets/server.env run --rm app bt mt5 smoke` shall log in to the server's demo account, read EURUSD bars, open and close a demo order and exit 0 (ARCH-6.9). (covers `B0.7`)
- **AC-33** WHEN the `mt5` container is stopped, its supervisor shall ask the terminal to close without force (D-8), and the container shall exit within its 60 s grace period with an exit code other than 137. (covers `B0.7`)
- **AC-34** WHEN `deploy/bootstrap.sh server` finishes, the server's sshd shall refuse password and root logins (`sshd -T` shows `passwordauthentication no`, `permitrootlogin no`) (D-7). (covers `B0.7`)
- **AC-35** WHEN `deploy/bootstrap.sh server` finishes, ufw shall deny every incoming port except 22/tcp. (covers `B0.7`)
- **AC-36** WHEN `deploy/bootstrap.sh server` finishes, Docker shall be enabled at boot with `/etc/docker/daemon.json` setting `live-restore` and the `local` log driver with a size limit, at least 2 GB of swap shall be on, and the clock shall be synced. (covers `B0.7`)
- **AC-37** IF the SSH user that runs `bootstrap.sh` has no key in its `authorized_keys`, THEN `bootstrap.sh` shall exit 1 with `no SSH key for <user>; refusing to turn off password login` before changing anything. (covers `B0.7`)
- **AC-38** WHEN `deploy/bootstrap.sh server` runs a second time, it shall change nothing, print what it checked and exit 0. (covers `B0.7`)

## 6. Edge cases

- 6.1 SSH host key of the server not yet known → the Docker context fails like AC-6; the admin runs `ssh vultr-trading-app` once and accepts the key.
- 6.2 Demo account expired, wrong password or logged out → `mt5` unhealthy; AC-12 on deploy, AC-21 `terminal not connected` afterwards; `mt5-check` prints the journal's reason (`B0-mt5-terminal` AC-3).
- 6.3 A non-demo login on any target → `mt5` and `api` unhealthy (AC-21), the bridge refuses orders (`B0-mt5-bridge` D-5).
- 6.4 The bridge restarts while `api` runs → `api` answers 503 until it is back (AC-21, AC-31) and is not restarted; Docker does not restart unhealthy containers (`deploy-ops` 2.2), and `api` needs no restart.
- 6.5 Server reboot → Docker starts at boot (AC-36) and `restart: unless-stopped` brings back `mt5` and `api`.
- 6.6 First deploy to the server → building the `mt5` image downloads Wine and the installer (about 2 min on `local`, slower on 2 vCPU); `WAIT_TIMEOUT` counts only the start, not the build.
- 6.7 A `bt` run (`compose run --rm app`) is in progress during a deploy → it keeps running on the old image and is not stopped by `--remove-orphans`, which only removes services no longer in the compose file.
- 6.8 Uncommitted changes outside `backtester/` on `local` → AC-8 tags only images whose own files changed; on `server` AC-7 refuses any change in the tree.
- 6.9 Disk full on the server → the deploy fails at build; `status.sh` shows disk use (AC-13); alerting is B5.4.
- 6.10 `get_price` over a long market closure (Christmas, New Year) → the newest M1 bar of the last 7 days still exists; a symbol with none returns `no bars in the last 7 days for <symbol>`.
- 6.11 `bt mt5 depth` on the server before it is resized → may use most of the 3.3 GiB and swap; not run on the server until 3.9. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server is resized (1.4), so this limit no longer applies.*

## 7. Non-functional requirements

- 7.1 Security: published ports bind to `127.0.0.1` only (AC-23, `deploy-ops` 4.1); the server is reached through SSH, the API and MCP through an SSH tunnel (D-3). Each service gets only its own variables through `environment:` with `${VAR:?}`, never `env_file:` (`deploy-ops` 4.4). Scripts never print `docker compose config` (`deploy-ops` 4.5).
- 7.2 Security: the MCP tools and spike endpoints only read. Nothing in this spec places, changes or closes an order through the API or MCP (ARCH-5.2).
- 7.3 Reliability: `api` has `restart: unless-stopped`, `init: true`, exec-form command, a health check with a short `start_period`, and `depends_on` `mt5` healthy with `restart: true` (`deploy-ops` 2.1, 2.4). Containers run with `TZ=UTC`.
- 7.4 Observability: logs go to stdout and stderr as JSON lines (AC-24, `deploy-ops` 2.8); Docker on the server keeps them with size limits (AC-36).
- 7.5 Capacity: on the server (3.3 GiB RAM) `mt5` idles at about 0.5 GiB (`backtester/INSIGHTS.md`); `api` stays under 300 MiB **[P]**, measured on the server and recorded in `backtester/INSIGHTS.md`. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server has 8192 MB RAM (1.4); the `api` budget stays 300 MiB.*
- 7.6 Performance: a deploy that changes neither image (AC-10) finishes within 60 s **[P]** on the server, not counting the SSH connection.

## 8. Inputs (provenance)

- 8.1 Target files: Docker context, SSH target, port, wait timeout, the demo login, password and server — [deterministic: `deploy/targets/<target>.env`]
- 8.2 Server demo account: a second `MetaQuotes-Demo` account, opened by the admin on 2026-12-07, never used by `local` (`B0-mt5-terminal` D-5) — [deterministic: `deploy/targets/server.env`]
- 8.3 Image tags: commit short SHA and tree hash of `backtester/mt5bridge/` — [deterministic: git]
- 8.4 Bridge client, broker profile and `bt mt5 smoke` — [reused: `B0-mt5-bridge`]
- 8.5 `mt5` image, its health check and supervisor — [reused: `B0-mt5-terminal`]
- 8.6 Health checks of `api` — [external: the MT5 terminal through the bridge, 2 calls (`health`, `account`) per check, every 30 s **[P]**]
- 8.7 MCP tool calls — [external: the MT5 terminal through the bridge, 1 `bars` call per `get_price` (up to about 10,000 M1 bars), 1 `account` call per `account_info`]
- 8.8 Server connection: `SSH_TARGET=vultr-trading-app`, an alias in the admin's `~/.ssh/config` with the host, user `trading` and its SSH key; key login only, no password in any repo file — [deterministic: `~/.ssh/config`]

## 9. Untrusted inputs

- 9.1 MCP tool arguments and REST query parameters (sent by a model or any caller on the tunnel) — the symbol must be one of the broker profile's plain symbols; any other argument is rejected by the input schema; data, never instructions: never run, followed or shown unescaped.
- 9.2 Broker strings in responses: server name, error texts from the bridge — passed on as JSON strings with control characters removed (`B0-mt5-bridge` 9.1); data, never instructions: never run, followed or shown unescaped.
- 9.3 Target files — read as `KEY=VALUE` lines, never run as shell code **[P]**; values with control characters are rejected; data, never instructions.

## 10. Decisions

- **D-1** One `app` image runs two services: `api`, long-running (`uvicorn`, REST, health, MCP), and `app`, the run-once `bt` service of ARCH-6.9, unchanged. `implement` adds `api` to ARCH-6.9. Why: ARCH-6.9 keeps working, and one image means `bt` and the API run the same code. Rejected: `docker exec` into a long-running `app` for `bt` — changes ARCH-6.9 and mixes a CLI's lifetime with the server's; a separate image for `api` — two builds of the same code.
- **D-2** **[P]** The `app` image is tagged with the commit's short SHA, the `mt5` image with the short git tree hash of `backtester/mt5bridge/`. It narrows `deploy-ops` 1.4 (one SHA for every image); the skill change is proposed to the founder. Why: with one SHA, every deploy recreates `mt5`, so the terminal logs in again (12–50 s) and later live runs are interrupted; the tree hash changes only when the image's own files do. Rejected: the commit SHA for both — needless terminal restarts; a hand-kept version for `mt5` — forgotten bumps ship stale images.
- **D-3** **[P]** Every published port binds to `127.0.0.1` on every target. The admin reaches the server's API and MCP through an SSH tunnel (`ssh -L 8000:127.0.0.1:8000 vultr-trading-app`). Tailscale or public access is decided by the B2 spec that serves the web UI. `implement` adds this to ARCH-6. Why: there is no login (ARCH-5.2), and for one admin without a UI a tunnel needs no new software. Rejected: Tailscale now (`deploy-ops` 4.2 default) — one more service before anything needs it; public access — anyone could call the API.
- **D-4** **[P]** `GET /api/v1/health` reports whether `backtester` can do its job: 200 only when the bridge answers, the terminal is connected and the account is demo; otherwise 503 with a reason. The `api` health check uses it. Why: `deploy.sh --wait` then waits for the bridge itself, which closes the `backtester/INSIGHTS.md` open question about `app` starting before the bridge listens; a non-demo login shows up before any order (ARCH-7.2). Rejected: a liveness-only health endpoint — a deploy passes while nothing works.
- **D-5** **[P]** MCP is served by `api` at `/mcp` over Streamable HTTP. Its tools call two spike REST endpoints, `GET /api/v1/mt5/price` and `GET /api/v1/mt5/account`, through HTTP (`backtester/main-spec` D-11); B4 may replace both endpoints and both tools. Why: the B0.6 proof then uses the same path B4 builds on (ARCH-4.7). Rejected: tools calling the bridge client directly — a second path that B4 would remove; stdio transport — needs a process on the caller's machine, not reachable from OpenClaw on another host.
- **D-6** **[P]** `get_price` returns the close of the newest M1 bar in the last 7 days, read through the bridge's existing `bars` operation; `account_info` returns the fields of the bridge's `account` operation, with no balance or equity. Why: no change to the bridge's allow-list (`B0-mt5-bridge` AC-1) for a spike. Rejected: a new `quote` operation for bid and ask — widens the bridge for two spike tools; balance and equity — the bridge does not read them yet; B3 adds them.
- **D-7** **[P]** The server target is the existing Vultr instance, used as user `trading`, the only user `deploy.sh` and `bootstrap.sh` log in as. `bootstrap.sh` hardens this host as it is (password and root SSH login off, ufw only 22/tcp, `daemon.json`, Docker at boot, swap, clock sync) and works on a fresh Ubuntu LTS host too. It narrows `deploy-ops` bootstrap step 1 (a new `deploy` user); the skill change is proposed to the founder. Why: the host already has `trading` with the SSH key and the `docker` group. Root SSH login goes off too, so the admin's root alias `vultr-trading` stops working; root stays reachable from the Vultr console (founder, 2026-12-07). Rejected: rebuilding the server from scratch — nothing on it needs that; keeping password login — the root password was kept in a plain file. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server was rebuilt as a new instance (1.4), since the plan change on the old one never took effect; `trading` was created by hand before `bootstrap.sh`, and the data was copied over.*
- **D-8** **[P]** When the `mt5` container stops, the supervisor closes the terminal with WM_CLOSE (`wine taskkill /im terminal64.exe`, without `/f`) and waits for it to exit before stopping the rest. Why: the terminal now exits about 20 ms after SIGTERM, so the 60 s grace period goes unused and it is unknown whether it saves its data (`backtester/INSIGHTS.md` Open Questions). Rejected: SIGTERM only — may lose terminal data on every deploy that recreates `mt5`.
- **D-9** **[P]** `deploy.sh` refuses uncommitted changes for every target except `local`, which deploys them with a `-dirty` tag. Why: an image on the server always matches a commit; `local` is where changes are tried before committing. Rejected: refusing on `local` too — slows testing the real image; allowing on the server — its image tag would name a commit it does not match.

## 11. Open questions

_None._
