# Plan: B0 Deploy skeleton, health endpoint and minimal MCP

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b0-deploy-skeleton` · Workflow: multi-agent

## 1. Constraints

- 1.1 Onion layers: the FastAPI app and the MCP server are in `entrypoints/` and wire everything there. Pure rules (trade and margin mode names, the health reason) go in `domain/market/terminal.py`. The bridge is reached only through the existing `BridgeClient` and `Mt5` in `adapters/mt5/client.py`. Add no `Protocol`. — ARCH-4.1, ARCH-4.3, skill `onion-architecture`
- 1.2 Each MCP tool makes one HTTP request to the REST API at `API_SELF_URL` (default `http://127.0.0.1:8000`, the port inside the container) with `httpx.AsyncClient`. It never calls the bridge client. REST handlers that call the bridge are plain `def`, so they run in FastAPI's thread pool. That way a tool's loopback request can't deadlock uvicorn's single event loop. — AC-30, D-5, `backtester/main-spec` D-11
- 1.3 Image tags (founder, 2026-12-07):
  - Every service's `image:` is `backtester-app:current` or `backtester-mt5:current`. `build.tags` adds `backtester-app:${APP_TAG:-dev}` and `backtester-mt5:${MT5_TAG:-dev}`.
  - `deploy.sh` sets `APP_TAG` to the commit's short SHA and `MT5_TAG` to the short tree hash of `mt5bridge/`, each with `-dirty` on `local` (AC-8).
  - When a non-dirty tag already exists on the target, `deploy.sh` reuses that image and only moves `current` to it with `docker tag`. It builds only missing or dirty tags (AC-1 read as "build the missing ones").
  - `up` runs without the tag variables, so the config of an unchanged service never changes. Compose recreates a container only when the image behind `current` changes (AC-10).
  - So the AC-32 command and the README's `compose run app` commands use the deployed images as written.
  - `IMAGE_TAG` goes away.
- 1.4 Secrets:
  - The target file is read as `KEY=VALUE` lines by `deploy/lib.sh`, never with `source` or `eval`. A value with a control character is refused, and the error names only the key.
  - Services get variables only through `environment:` with `${VAR:?}`, never `env_file:`.
  - `api` gets no MT5 credentials.
  - No script prints `docker compose config` or any value from the target file except the non-secret settings.
  - — AC-18, 7.1, 9.3, `deploy-ops` 4.4, 4.5
- 1.5 Ports:
  - The only published ports are `127.0.0.1:${API_PORT:-8000}:8000` (`api`) and the existing `127.0.0.1:5900` (VNC).
  - Port 8100 stays unpublished.
  - — AC-23, D-3, ARCH-3.9
- 1.6 Scripts:
  - `bash` with `set -euo pipefail`. Each script `cd`s to its own folder and sources only `deploy/lib.sh`.
  - Every `docker` command goes through `run`, which prints `+ <command>` to stderr first.
  - Target settings and defaults:
    - `DOCKER_CONTEXT` defaults to `default` for `local` and is required for any other target.
    - `SSH_TARGET` is required for any target but `local`.
    - `WAIT_TIMEOUT` defaults to 300, an integer.
    - `API_PORT` defaults to 8000.

    So the existing `local.env` works unchanged.
  - Times printed for people are `YYYY-MM-DD HH:MM:SS Kyiv`.
  - — AC-17, `deploy-ops` 7.4, `backtester/main-spec` D-12
- 1.7 Script tests never touch the real Docker or the server:
  - They put `tests/bin/` first on `PATH`. In there, `docker` records its argv and answers from a scenario file. `ssh` runs non-`sudo` commands locally under a fake `HOME` and only records `sudo` ones.
  - They use real `git` in a temporary copy of the project, made by `tests/scripts.py`.
  - Tests that need the `mt5` container carry `@pytest.mark.mt5` and use only `deploy/targets/local.env`. — `backtester/CLAUDE.md`, `backtester/INSIGHTS.md` Codebase Patterns
- 1.8 Test names start with `test_ac<N>_` for the criterion they prove, so that `-k ac<N>_` selects them in Verification.
- 1.9 Broker strings (server name, bridge error text) leave the API only after `clean()` from `adapters/mt5/client.py`. — 9.2
- 1.10 Docker differs between targets: Engine 28.1 with Compose v5.1 on `local`, Engine 29.7 with Compose v5.5 on `server`. Use only flags that both versions support. — spec 1.4
- 1.11 `implement` deploys only to `local`. After `implement`, the founder (or the main session, when the founder asks) runs these steps on the server; B0 is `done` only after them (founder, 2026-12-07):
  1. Add `DOCKER_CONTEXT=server`, `SSH_TARGET=vultr-trading-app`, `API_PORT` and `WAIT_TIMEOUT` to the founder's `deploy/targets/server.env`.
  2. Run `deploy/bootstrap.sh server`. It asks for the `trading` sudo password through `ssh -t`.
  3. Run `./deploy.sh server`.
  4. Run the AC-32 smoke test.
  5. Do the AC-29 MCP check.
  6. Record `api` memory (7.5) and the time of an unchanged deploy (7.6) in `backtester/INSIGHTS.md`.
- 1.12 With the result docs, `implement` also does these (founder, 2026-12-07; D-1, D-2, D-3, D-7):
  - Bring the `deploy-ops` skill in line with the spec: SKILL.md 1.4 (the `<tree>` tag for `mt5` and the `current` alias), 4.2 (SSH tunnel until B2) and bootstrap step 1 (the existing `trading` user), plus the matching parts of TEMPLATES.md.
  - Add `api` to ARCH-6.9 and the SSH tunnel to ARCH-6.

## 2. Steps

### 2.1 [ ] Compose services, image tags, target files, script library and test harness
- Covers: AC-2, AC-3, AC-4, AC-19, AC-22, AC-23
- Files: `backtester/compose.yaml` (change), `backtester/Dockerfile` (change), `backtester/pyproject.toml` (change), `backtester/uv.lock` (change), `backtester/deploy/lib.sh` (new), `backtester/deploy/targets/local.env.example` (change), `backtester/deploy/targets/server.env.example` (new), `backtester/tests/test_mt5_compose.py` (change), `backtester/tests/test_target_file.py` (new), `backtester/tests/scripts.py` (new), `backtester/tests/bin/docker` (new), `backtester/tests/bin/ssh` (new)
- Skills: deploy-ops, uv
- Do:
  - Dependencies: add pinned `fastapi` (0.165.2), `uvicorn` (0.55.0) and `mcp` (2.3.0), or the newest versions at install time.
  - Dockerfile: at the end of the final stage, add `ARG APP_VERSION=dev` and `ENV APP_VERSION=$APP_VERSION`.
  - `compose.yaml`:
    - Images as in 1.3. `app` passes `build.args.APP_VERSION: ${APP_TAG:-dev}`.
    - `app`: unchanged except the image (profile `cli`, `restart: "no"`).
    - New `api` service: same image and build as `app`, `restart: unless-stopped`, `init: true`, `stop_grace_period: 30s`.
    - `api` command: `["uvicorn", "--factory", "backtester.entrypoints.api:create_app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--timeout-graceful-shutdown", "20"]`.
    - `api` environment: `{TZ: UTC, MT5_BRIDGE_URL: http://mt5:8100}`. Ports as in 1.5. `depends_on` `mt5` with `service_healthy` and `restart: true`.
    - `api` health check: a Python `urllib` request to `http://127.0.0.1:8000/api/v1/health` with a 12 s timeout, exiting 0 only on 200. `interval: 30s`, `timeout: 15s`, `retries: 3`, `start_period: 30s`, `start_interval: 2s`.
  - Example target files:
    - `server.env.example`: `DOCKER_CONTEXT=server`, `SSH_TARGET=vultr-trading-app`, `API_PORT=8000`, `WAIT_TIMEOUT=300`, `MT5_LOGIN=`, `MT5_PASSWORD=`, `MT5_SERVER=MetaQuotes-Demo`.
    - `local.env.example`: the same with `DOCKER_CONTEXT=default` and no `SSH_TARGET`.
  - `deploy/lib.sh`:
    - `load_target <target>` refuses a missing file and one with any group or other permission bit, with the exact AC-2 and AC-3 texts, before any `docker` call. It parses the lines by 1.4, sets the settings by 1.6, and exports `TARGET` and `ENV_FILE`.
    - `run <cmd…>` as in 1.6.
    - `dc <args…>` runs `run docker --context "$DOCKER_CONTEXT" compose --env-file "$ENV_FILE" "$@"`.
    - `kyiv <iso-utc>` gives `YYYY-MM-DD HH:MM:SS Kyiv`. Hand-computed case: `2026-12-07T10:02:11.123456789Z` gives `2026-12-07 12:02:11 Kyiv`.
  - Test harness:
    - `tests/bin/docker` is an executable Python script. It appends its argv as a JSON line to `$FAKE_DOCKER_DIR/calls.jsonl` and answers from `$FAKE_DOCKER_DIR/scenario.json`, a list of `{match: [argv words…], stdout, exit}` where the first match wins and the default is exit 0 with no output.
    - `tests/bin/ssh` is as in 1.7.
    - `tests/scripts.py` provides `project_copy(tmp_path) -> Path` and `run_script(project, name, *args, scenario=[], home=None) -> (CompletedProcess, calls)`.
    - `project_copy` copies `backtester/` without `.venv`, data or target files into `<tmp>/repo/backtester`, commits it in a fresh git repo, and writes `deploy/targets/local.env` and `server.env` (mode 600) with dummy values, among them `MT5_PASSWORD=dummy-pw-7731`.
  - Tests:
    - Update `test_mt5_compose.py`: three services, the `current` images, and `api`'s ports, health check, environment and dependency. AC-4: a missing or empty MT5 variable fails `config` for a build of `api` alone too.
    - `test_target_file.py` sources `lib.sh` in `bash -c`: AC-2, AC-3, defaults, a control character refused, and a line such as `X=$(touch pwned)` never run.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5_compose.py tests/test_target_file.py`

### 2.2 [ ] Health endpoint, spike REST endpoints and request log
- Covers: AC-20, AC-21, AC-24, AC-31
- After: 2.1
- Files: `backtester/src/backtester/domain/market/terminal.py` (new), `backtester/src/backtester/adapters/mt5/client.py` (change), `backtester/src/backtester/adapters/mt5/checks.py` (change), `backtester/src/backtester/entrypoints/api.py` (new), `backtester/tests/api_server.py` (new), `backtester/tests/test_api.py` (new)
- Skills: onion-architecture
- Do:
  - `domain/market/terminal.py`:
    - `TRADE_MODES = {0: "demo", 1: "contest", 2: "real"}` and `MARGIN_MODES = {0: "netting", 1: "exchange", 2: "hedging"}`. `checks.py` imports `TRADE_MODES` from here.
    - `health_reason(connected: bool, trade_mode: int | None) -> str | None` returns `terminal not connected`, `not a demo account` or `None`.
  - `client.py`: add `Mt5Unavailable(Mt5Error)`, raised for the existing connect and timeout errors with unchanged messages.
  - `create_app(*, bridge_url=None, brokers_dir=None, version=None, self_url=None, now=None) -> FastAPI`:
    - Each argument defaults from its env var: `MT5_BRIDGE_URL`, `BT_BROKERS_DIR`, `APP_VERSION` (default `dev`), `API_SELF_URL`; `now` defaults to the UTC clock.
    - Its health client uses a 5 s connect and read timeout for `health` and `account` (AC-21, each call).
  - `GET /api/v1/health`:
    - Order: bridge `health`, then `account`.
    - `Mt5Unavailable` gives `bridge unavailable`. A bridge error `MT5 not connected`, or `connected: false`, gives `terminal not connected`. A `trade_mode` other than 0 gives `not a demo account`.
    - 200 body: exactly the AC-20 shape.
    - 503 body: `{"status": "degraded", "version": …, "reason": …}`.
    - Each success caches the broker profile of `account.server` for the price endpoint.
  - `GET /api/v1/mt5/account` returns `{login, server, trade_mode, margin_mode, leverage, currency}`, with mode names from the domain maps.
  - `GET /api/v1/mt5/price?symbol=`:
    - Checks the symbol against the cached profile's plain symbols, or the union of all profiles' when none is cached. An unknown one gets 422 `{"detail": "unknown symbol: <clean(symbol)>"}` with no bridge call.
    - Then finds the profile (one `account` call only when none is cached) and calls `Mt5.bars(symbol, "M1", now-7d, now)`.
    - Returns the newest bar as `{"symbol", "close", "time": "YYYY-MM-DDTHH:MM:SSZ"}`, or 404 `{"detail": "no bars in the last 7 days for <symbol>"}`.
  - Bridge errors on both spike endpoints: `Mt5Unavailable` gives 503 `{"detail": "MT5 bridge unavailable"}`. Any other `Mt5Error` gives 503 with its cleaned text.
  - Middleware: one JSON line per request to stdout, `{"time": "<UTC ISO>Z", "method", "path", "status", "ms"}`, where `ms` is an integer and `path` has no query string.
  - `tests/api_server.py`:
    - A `running_api(**create_app_kwargs)` context manager runs uvicorn in a thread on `127.0.0.1:0` and yields its URL.
    - Tests combine it with the `bridge` fixture (real bridge, `FakeMt5`).
    - Cases: a port nobody listens on for `bridge unavailable`; `fake.connected = False`; `fake.trade_mode = 2`; `fake.delay = 6` for the 5 s timeout.
    - Hand-computed bar: server time 2026-12-04 23:59 (`Europe/Athens`, UTC+2) gives `2026-12-04T21:59:00Z`.
- Check: `uv run pytest -q -x --tb=short tests/test_api.py && uv run lint-imports --no-cache`

### 2.3 [ ] MCP endpoint with `get_price` and `account_info`
- Covers: AC-25, AC-26, AC-27, AC-28, AC-29, AC-30 (AC-29 is proven on the server, 1.11)
- After: 2.2
- Files: `backtester/src/backtester/entrypoints/mcp_server.py` (new), `backtester/src/backtester/entrypoints/api.py` (change), `backtester/tests/test_mcp.py` (new)
- Skills: onion-architecture, mcp-builder
- Do:
  - `build_mcp(self_url: str)` returns the server from the `mcp` SDK, stateless, over Streamable HTTP. Check the 2.x API in the installed package: names changed from 1.x.
  - `create_app` mounts it so that the URL is exactly `/mcp`, with no redirect to `/mcp/`, and runs its session manager in the app lifespan.
  - Tools, each with a one-line description and an input schema that refuses extra arguments:
    - `get_price(symbol: str)` calls `GET /api/v1/mt5/price`.
    - `account_info()` calls `GET /api/v1/mt5/account`.
    - Each returns the JSON body. A non-2xx answer becomes a tool error whose text is the REST `detail`.
  - Tests use the SDK's Streamable HTTP client against `running_api` with `self_url` set to its own URL. They call `anyio.run` inside plain test functions, so no async plugin is needed.
    - AC-25: list the tools.
    - AC-26: the EURUSD bar from 2.2.
    - AC-27: `XXXUSD` gives `unknown symbol: XXXUSD`, and `FakeMt5` recorded no call.
    - AC-28: the field names and mode names.
    - AC-30: exactly one `GET /api/v1/mt5/price` line in the request log per call.
    - AC-31: bridge down gives `MT5 bridge unavailable`.
- Check: `uv run pytest -q -x --tb=short tests/test_mcp.py && uv run lint-imports --no-cache`

### 2.4 [ ] `status.sh`, `logs.sh` and `stop.sh`
- Covers: AC-13, AC-14, AC-15, AC-16, AC-17, AC-18
- After: 2.1
- Files: `backtester/status.sh` (new), `backtester/logs.sh` (new), `backtester/stop.sh` (new), `backtester/tests/test_ops_scripts.py` (new)
- Skills: deploy-ops
- Do:
  - `status.sh <target>` prints:
    - `images: app <tag> mt5 <tag>`. Each is the container's image tag that is not `current`, found through `docker inspect` of the container and `docker image inspect` of its image.
    - One line per long-running service: `<service> <state> <health> started <Kyiv time>`.
    - `health: <body>`. The body comes from `dc exec -T api python -c …`, and it is printed even on a 503.
    - `disk:` lines for each `backtester_*` volume from `docker system df -v` and for `/`, from `df -h /host` in a throwaway `backtester-app:current` container with `/` mounted read-only.
  - `status.sh` exits 0 only when `mt5` and `api` are both running and healthy; a missing container counts as not healthy (AC-14).
  - `logs.sh <target> [service] [--since <d>]` runs `dc logs -f --tail 200 [--since <d>] [service]`.
  - `stop.sh <target>` runs `dc stop`, then `docker stop` for any running container labelled `com.docker.compose.project=backtester`, such as a `compose run` container. It never runs `down` or removes a volume.
  - Tests use `tests/scripts.py`. For every script: each recorded `docker` call appears as `+ docker …` on stderr (AC-17); `config` is never called; `dummy-pw-7731` is in no output (AC-18).
- Check: `uv run pytest -q -x --tb=short tests/test_ops_scripts.py`

### 2.5 [ ] `deploy.sh`
- Covers: AC-1, AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12, AC-17, AC-18
- After: 2.4
- Files: `backtester/deploy.sh` (new), `backtester/tests/test_deploy_script.py` (new)
- Skills: deploy-ops
- Do, in order:
  1. `load_target`.
  2. Git and tags:
     - Not `local`: any line from `git status --porcelain` (untracked files included) gives `working tree not clean`, exit 1.
     - `APP_TAG=$(git rev-parse --short HEAD)` and `MT5_TAG=$(git rev-parse --short HEAD:./mt5bridge)`.
     - On `local`: when `git status --porcelain --` shows changes in `Dockerfile .dockerignore pyproject.toml uv.lock src brokers`, add `-dirty` to `APP_TAG`; when it shows changes in `mt5bridge`, add `-dirty` to `MT5_TAG`. Print `deploying uncommitted changes as <tag>` for each.
  3. Docker:
     - Not `local`: create the context with `ssh://$SSH_TARGET` if `docker context inspect` fails.
     - Run `timeout 60 docker --context … info`. On failure print `cannot reach Docker on <target>` and exit 1.
  4. Images: for `api` (`backtester-app`) and `mt5` (`backtester-mt5`), reuse or build by 1.3, building with `dc build <service>` and the tag variables exported.
  5. `dc up -d --remove-orphans --wait --wait-timeout "$WAIT_TIMEOUT"`, without the tag variables. On failure:
     - `dc ps -a`;
     - `dc logs --no-color --tail 100 <service>` for each service that is not healthy;
     - exit 1, with the containers left running.
  6. Prune, for each repository: skip `current`, list the tags newest first, keep 3, and never remove an image that any container (`docker ps -a`) uses. Remove the rest with `docker image rm <repo>:<tag>`.
  7. Run `./status.sh <target>` and exit with its code.
- Tests use `tests/scripts.py` with a real git copy:
  - AC-2 and AC-3: no `docker` call.
  - AC-5: the `context create` argv.
  - AC-6: the message and no `build` call.
  - AC-7: a changed file, and separately an untracked file.
  - AC-8: a change only in `mt5bridge/` gives `<tree>-dirty` and a plain app tag.
  - AC-9: the tags equal the `git rev-parse` output.
  - AC-10: an existing tag gives `tag` only, with no `build`.
  - AC-11: 5 tags, one of them in use.
  - AC-12: `up` fails.
  - AC-17 and AC-18 as in 2.4.
- Check: `uv run pytest -q -x --tb=short tests/test_deploy_script.py`

### 2.6 [ ] Clean terminal stop and `bootstrap.sh`
- Covers: AC-33, AC-34, AC-35, AC-36, AC-37, AC-38
- After: 2.1
- Files: `backtester/mt5bridge/mt5ctl.py` (change), `backtester/tests/test_mt5ctl_launch.py` (change), `backtester/deploy/bootstrap.sh` (new), `backtester/tests/test_bootstrap.py` (new)
- Skills: deploy-ops
- Do:
  - `mt5ctl.launch(..., close_cmd=CLOSE_CMD, stop_timeout=STOP_TIMEOUT)` with `CLOSE_CMD = ["wine", "taskkill", "/im", "terminal64.exe"]`, without `/f` (D-8). On SIGTERM it:
    1. prints `mt5ctl: closing terminal`;
    2. runs `close_cmd`;
    3. waits up to `stop_timeout` (45 s, below `stopwaitsecs=50`) for the terminal to exit;
    4. if it hasn't, falls back to `terminate()`, then `kill()`;
    5. prints `mt5ctl: terminal exited after <n> s`.
  - Tests:
    - A fake terminal that exits once `close_cmd` has written a marker file: no `terminate()`.
    - A `close_cmd` that does nothing, with `stop_timeout=1`: the fallback runs.
  - `deploy/bootstrap.sh server`, on the founder's machine:
    1. `load_target`.
    2. `ssh $SSH_TARGET` prints `id -un` and counts the key lines (`^(ssh-|ecdsa-|sk-)`) in `~/.ssh/authorized_keys`. With none, print the AC-37 text and exit 1, before any `sudo`.
    3. Copy the script to `/tmp/bt-bootstrap.sh` on the server.
    4. Run `ssh -t $SSH_TARGET sudo bash /tmp/bt-bootstrap.sh --remote <user>`.
  - Remote part, on the server: each item checks first, changes only what differs, and prints `ok <item>` or `changed <item>`.
    - Docker: install it from Docker's apt repository with the compose plugin when it's missing; `systemctl enable --now docker`; the user is in the `docker` group.
    - `/etc/docker/daemon.json`: `live-restore` and the `local` log driver with `max-size 20m`, `max-file 5`. Restart Docker only when this file changed.
    - sshd: write `/etc/ssh/sshd_config.d/00-hardening.conf` with `PasswordAuthentication no`, `KbdInteractiveAuthentication no` and `PermitRootLogin no`. It sorts before cloud-init's `50-cloud-init.conf`, and sshd keeps the first value it reads. Run `sshd -t`, then reload `ssh`, then check `sshd -T`.
    - ufw: default deny incoming, allow `22/tcp`, delete every other allow rule (the 8083 leftover), enable.
    - Swap: at least 2 GB, otherwise add `/swapfile` with an fstab entry.
    - Clock: `timedatectl set-ntp true` unless it already shows `System clock synchronized: yes`.
  - Tests use the fake `ssh` with a temporary `HOME`:
    - AC-37: refusal with an empty `authorized_keys`, with no `sudo` call recorded.
    - With a key line, the `sudo … --remote trading` call is recorded.
    - `bash -n deploy/bootstrap.sh` passes.
- Check: `uv run pytest -q -x --tb=short tests/test_mt5ctl_launch.py tests/test_bootstrap.py`

### 2.7 [ ] End-to-end deploy on the local `mt5` container
- Covers: AC-1, AC-10, AC-20, AC-21, AC-22, AC-32, AC-33 (AC-32 is proven on the server, 1.11)
- After: 2.3, 2.5, 2.6
- Files: `backtester/tests/test_deploy_local.py` (new)
- Skills: deploy-ops
- Do: `@pytest.mark.mt5` tests on `deploy/targets/local.env`, with no volume deletion:
  - AC-1: `./deploy.sh local` exits 0, prints `mt5` and `api` healthy, and `curl 127.0.0.1:<API_PORT>/api/v1/health` gives 200 with `mode: demo`.
  - AC-10: a second run with no change keeps the `mt5` container ID and `StartedAt`.
  - AC-21: after `supervisorctl stop bridge` in `backtester-mt5`, the health endpoint returns 503 `bridge unavailable`. Then `start bridge`.
  - AC-32 on `local`: after the deploy, `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 smoke` exits 0, with no image build and the same `mt5` container ID. This proves the `current` tags of 1.3. Skip it while the market is closed, as `tests/test_mt5_bridge_container.py` does.
  - AC-33: `docker stop backtester-mt5` takes under 60 s, gives an exit code other than 137, and the log shows `closing terminal`. The test ends by running `./deploy.sh local` again.
- Check: `./check.sh && uv run pytest -q -m mt5 --collect-only tests/test_deploy_local.py`

## 3. Verification

- AC-1 — `uv run pytest -q -m mt5 tests/test_deploy_local.py -k ac1_`
- AC-2 — `uv run pytest -q tests/test_target_file.py tests/test_deploy_script.py -k ac2_`
- AC-3 — `uv run pytest -q tests/test_target_file.py tests/test_deploy_script.py -k ac3_`
- AC-4 — `uv run pytest -q tests/test_mt5_compose.py -k ac4_`
- AC-5 — `uv run pytest -q tests/test_deploy_script.py -k ac5_`
- AC-6 — `uv run pytest -q tests/test_deploy_script.py -k ac6_`
- AC-7 — `uv run pytest -q tests/test_deploy_script.py -k ac7_`
- AC-8 — `uv run pytest -q tests/test_deploy_script.py -k ac8_`
- AC-9 — `uv run pytest -q tests/test_deploy_script.py -k ac9_`
- AC-10 — `uv run pytest -q -m mt5 tests/test_deploy_local.py -k ac10_`
- AC-11 — `uv run pytest -q tests/test_deploy_script.py -k ac11_`
- AC-12 — `uv run pytest -q tests/test_deploy_script.py -k ac12_`
- AC-13 — `uv run pytest -q tests/test_ops_scripts.py -k ac13_`
- AC-14 — `uv run pytest -q tests/test_ops_scripts.py -k ac14_`
- AC-15 — `uv run pytest -q tests/test_ops_scripts.py -k ac15_`
- AC-16 — `uv run pytest -q tests/test_ops_scripts.py -k ac16_`
- AC-17 — `uv run pytest -q tests/test_ops_scripts.py tests/test_deploy_script.py -k ac17_`
- AC-18 — `uv run pytest -q tests/test_ops_scripts.py tests/test_deploy_script.py -k ac18_`
- AC-19 — `uv run pytest -q tests/test_mt5_compose.py -k ac19_`
- AC-20 — `uv run pytest -q tests/test_api.py -k ac20_`
- AC-21 — `uv run pytest -q tests/test_api.py -k ac21_`
- AC-22 — `uv run pytest -q tests/test_mt5_compose.py -k ac22_`
- AC-23 — `uv run pytest -q tests/test_mt5_compose.py -k ac23_`
- AC-24 — `uv run pytest -q tests/test_api.py -k ac24_`
- AC-25 — `uv run pytest -q tests/test_mcp.py -k ac25_`
- AC-26 — `uv run pytest -q tests/test_mcp.py -k ac26_`
- AC-27 — `uv run pytest -q tests/test_mcp.py -k ac27_`
- AC-28 — `uv run pytest -q tests/test_mcp.py -k ac28_`
- AC-29 — On the server, after 1.11: open `ssh -L 8000:127.0.0.1:8000 vultr-trading-app`, add `http://127.0.0.1:8000/mcp` to Claude Code (`claude mcp add --transport http backtester http://127.0.0.1:8000/mcp`) and ask for the EURUSD price. Claude Code calls `get_price` and shows a bar whose time is within the last 7 days.
- AC-30 — `uv run pytest -q tests/test_mcp.py -k ac30_`
- AC-31 — `uv run pytest -q tests/test_api.py tests/test_mcp.py -k ac31_`
- AC-32 — On the server, after 1.11, while EURUSD trades: `./deploy.sh server` exits 0, then `docker --context server compose --env-file deploy/targets/server.env run --rm app bt mt5 smoke` exits 0 and prints the account, bars and a closed order.
- AC-33 — `uv run pytest -q -m mt5 tests/test_deploy_local.py -k ac33_`
- AC-34 — On the server, after `deploy/bootstrap.sh server`: `sudo sshd -T | grep -E '^(passwordauthentication|permitrootlogin) '` shows `no` for both, and `ssh -o PubkeyAuthentication=no vultr-trading-app` is refused.
- AC-35 — On the server: `sudo ufw status verbose` shows `deny (incoming)` and only `22/tcp` allowed. From the founder's machine, `nc -zv <server-ip> 8083` fails.
- AC-36 — On the server: `systemctl is-enabled docker` gives `enabled`, `/etc/docker/daemon.json` has `live-restore` and the `local` driver with `max-size`, `swapon --show` totals at least 2 GB, and `timedatectl` shows `System clock synchronized: yes`.
- AC-37 — `uv run pytest -q tests/test_bootstrap.py -k ac37_`
- AC-38 — On the server: a second `deploy/bootstrap.sh server` prints only `ok` lines and exits 0.

## 4. Open findings

_None._
