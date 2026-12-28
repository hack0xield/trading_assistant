# A0: `assistant` skeleton: package, deploy, store, backup, and a shared HTTPS proxy

- Status: done
- Stage: `A0.6`, `A0.7` (`assistant/main-spec` block 3)
- Sources: founder's interview (2026-12-24: the `chat.<server-ip>.sslip.io` address, every other item at its **[P]** answer; 2026-12-25: a shared proxy project for both apps, no project skill for the runtime; 2026-12-25, during implementing: AC-60 and D-6 at their **[P]**, then D-6's single retention group for both projects at its **[P]**); `roadmap-assistant.md` A0.6, A0.7; `assistant/main-spec` 4.1.1, 4.1.3, 4.2.1, 4.3.1, 4.3.5, 4.8.1, D-5, D-7, D-8, block 3; ARCH-6, ARCH-6.10, ARCH-6.11; `A0-runtime` 3.2, D-9; `B0-deploy-skeleton` (the deploy contract this spec repeats); `B1-run-store` AC-41–AC-52 (backups); `B2-run-viewer` D-2, AC-45–AC-49, AC-57 and `B6-open-access` D-1 (the proxy); skill `deploy-ops`; root `INSIGHTS.md` 2026-12-13 (service names on `trading`)
- Supersedes: `B2-run-viewer` D-2, in part: where the proxy runs and which target file sets `PUBLIC_HOST` and `PUBLIC_ACCESS` (D-1)
- Changed later: `A0-runtime` (2026-12-25, after this spec was done): AC-12
- Changed later: `A0-account-source` (2026-12-25, after this spec was done): AC-30
- Changed later: `A1-backtests-in-chat` (2026-12-26, after this spec was done): AC-5, AC-45
- Changed later: `A0-calendar` (2026-12-25, after this spec was done): AC-5, AC-6, AC-23
- Changed later: server upgrade (founder, 2026-12-26, after this spec was done): 7.1
- Changed later: `A1-evals` (2026-12-27, after this spec was done): AC-30
- Changed later: `A2-accounts` (2026-12-28, after this spec was done): AC-5, AC-23

## 1. Problem and motivation

- 1.1 `assistant/` holds no code yet. `A0-runtime` builds the login, the chat and the agent loop on a package, a deploy to `local` and `server`, a store that survives redeploys, and a public HTTPS address for the chat, none of which exist (`A0-runtime` 3.2). The founder, as admin, needs to deploy and operate `assistant` the same way as `backtester`, on the same server, without disturbing it.
- 1.2 Only one service can hold ports 80 and 443 on the host, and today `backtester`'s compose project runs it. A chat address served from there would go down with every `backtester` stop or failed deploy, so the proxy becomes a small project of its own that serves both apps (D-1).

## 2. Goals

- 2.1 An `assistant` Python package with onion layers enforced by import-linter, a chat app scaffold in `assistant/web/`, a fast check, and the project's `CLAUDE.md` and `README.md`.
- 2.2 `./deploy.sh`, `./status.sh`, `./logs.sh`, `./stop.sh`, `./backup.sh`, `./restore.sh` and `./asst.sh` for `local` and `server`, behaving as `backtester`'s do.
- 2.3 The `assistant` service runs healthy on the server, joined to `trading`, with its SQLite store on a volume and backed up daily.
- 2.4 A shared proxy project, `proxy/`, owns 80 and 443 and serves `backtester`'s public address and the chat's, with the same rules for `backtester` as today (D-1).
- 2.5 The chat app's placeholder opens over public HTTPS at `chat.<server-ip>.sslip.io` (D-2).
- 2.6 An `assistant` section in the `onion-architecture` skill, so `A0-runtime` builds on stated layer rules.
- 2.7 `backtester`'s daily backups keep `B1-run-store` AC-43's retention, which its snapshots from recreated containers escaped; the same flaw was found in `assistant`'s backup job and fixed in review (D-6). Besides the proxy move, this is the only change to `backtester`.

## 3. Non-goals

- 3.1 Login, chats, the agent loop, model calls, the usage ledger, `asst` trader commands and the isolation check on deploy — `A0-runtime`.
- 3.2 The `backtester` MCP client, the webhook receiver and the scheduler — block 5 and later (`assistant/main-spec` 8.2).
- 3.3 Rollback with `./deploy.sh <target> --ref <sha>` (`deploy-ops` 6.3) — `backtester` has none either; added for both projects when needed.
- 3.4 A real domain for the chat — the sslip.io name needs none (D-2); a domain later changes only the target files.
- 3.5 An off-server backup destination — as for `backtester` (`deploy-ops` 5.4).
- 3.6 The chat app's Claude Design round and `assistant/web/DESIGN.md` — after `A0-runtime` (`assistant/main-spec` D-11).
- 3.7 A0.7.2 — already met by the vendored skills in `.claude/skills/` and the "Agent systems" table of `.claude/skills/README.md` (branch `feature/vendor-agent-skills`); nothing to build.
- 3.8 Server bootstrap changes — ports 80 and 443 are already open for `PUBLIC_HOST` (`B2-run-viewer` AC-49), and `bootstrap.sh` stays in `backtester/`.
- 3.9 A0.7.1, a project skill for the runtime — the vendored skills (`claude-api`, `agents-best-practices`, `aui-*`) and the `A0-runtime` spec already hold what it would say (founder, 2026-12-25); one is written only if implementing shows a gap.
- 3.10 Backups of the proxy — its only state is its certificates, which Caddy obtains again.
- 3.11 Changes to what `backtester`'s public address passes — the proxy moves with its rules unchanged (`B2-run-viewer` D-2, `B6-open-access` D-1).

## 4. User stories

- 4.1 As the admin, I run `./deploy.sh server` in `assistant/` and open `https://chat.<server-ip>.sslip.io/` on my phone, so that I know `A0-runtime` has a running home before it is built.

## 5. Acceptance criteria

### Package and checks

- **AC-1** IF a module under `assistant/src/assistant/domain` imports from `app`, `adapters` or `entrypoints`, a module under `app` imports from `adapters` or `entrypoints`, or a module under `adapters` imports from `entrypoints`, THEN `uv run lint-imports` in `assistant/` shall exit non-zero and name the import. (covers `A0.6`)
- **AC-2** WHEN `./check.sh` runs in `assistant/`, it shall run ruff's lint and format check, import-linter, the Python tests, and the chat app's lint, type check and tests, and exit 0 only if every one passes. (covers `A0.6`)
- **AC-3** WHEN `./check.sh` runs, it shall change no tracked file and need no Docker, no model key and no network access beyond the machine.
- **AC-4** The repo shall hold `assistant/CLAUDE.md`, under 60 lines, naming the stack, commands, conventions and gotchas and ending with a line `Before starting → INSIGHTS.md`, and `assistant/README.md`, naming what the project is, its commands, its target-file variables and its ops scripts. (covers `A0.6`)

### Service

- **AC-5** WHILE the store can be opened and written, `GET /api/health` shall answer 200 with a JSON object holding `status` `ok`, `version` (the deployed image tag), `db` `ok` and `backtester` (`ok` or `unreachable`). (covers `A0.6`) *Changed after this spec was done, by `A0-calendar` AC-19, 2026-12-25: the health body also holds `calendar_fetched`, the UTC time of the last successful calendar fetch or `null`.* *Changed after this spec was done, by `A1-backtests-in-chat` AC-32 (D-8), 2026-12-26: the health body also shows the event cursor and the time of the last read of `backtester`'s event feed to its end, or that the feed can't be read.* *Changed after this spec was done, by `A2-accounts` AC-26, 2026-12-28: the health body also holds `accounts_polled`, the UTC time of the last successful account poll or `null`, and `accounts_poll_error`.*
- **AC-6** IF the store cannot be opened or written, THEN `GET /api/health` shall answer 503 with `status` `degraded` and `db` `error`, so the service's health check fails. (covers `A0.6`) *Changed after this spec was done, by `A0-calendar` AC-19, AC-21, 2026-12-25: the degraded body also holds `calendar_fetched`, `null` when the store can't be read.*
- **AC-7** IF `backtester` does not answer a read of its API that needs no MT5 within 2 s **[P]**, THEN `GET /api/health` shall report `backtester` `unreachable` and answer as AC-5 or AC-6 say. (covers `A0.6`)
- **AC-8** IF the store cannot be opened when the service starts, THEN the service shall log a line naming the database path and exit non-zero, so its restart policy starts it again (`deploy-ops` 2.2). (covers `A0.6`)
- **AC-9** WHEN the service answers a request, it shall write one JSON line to stdout with the UTC time, method, path, status code and duration in milliseconds, and no request body, cookie or header value. (covers `A0.6`)
- **AC-10** WHEN a browser opens `/`, the service shall answer the chat app built from `assistant/web/`: a page that names the assistant and shows the deployed version. (covers `A0.6`)
- **AC-11** WHEN the service is redeployed or restarted, or the host reboots, the store shall keep every row written before. (covers `A0.6`)

### Deploy and ops

- **AC-12** WHEN `./deploy.sh <target>` runs for `local` or `server` and every long-running service becomes healthy within `WAIT_TIMEOUT` seconds of the target file (default 300 **[P]**), `deploy.sh` shall build the image on that target's Docker daemon, start the services, print the output of `./status.sh <target>` and exit 0. (covers `A0.6`) *Changed after this spec was done, by `A0-runtime` AC-41, 2026-12-25: after the services are healthy, `deploy.sh` also runs the isolation check and exits non-zero when it fails, with the new version left up.*
- **AC-13** IF the target file is missing or readable by anyone but its owner, a variable a service needs is missing or empty, or the target's Docker daemon does not answer, THEN `deploy.sh` shall exit non-zero with a message that names the problem, and change no image or container. (covers `A0.6`)
- **AC-14** WHERE the target is not `local`, WHEN the Docker context named by the target file's `DOCKER_CONTEXT` does not exist, `deploy.sh` shall create it with host `ssh://<SSH_TARGET>` and continue. (covers `A0.6`)
- **AC-15** WHERE the target is not `local`, IF the git working tree has uncommitted changes, THEN `deploy.sh` shall exit 1 with a message saying the tree is not clean, and build nothing. (covers `A0.6`)
- **AC-16** WHERE the target is `local`, WHEN the git working tree has uncommitted changes, `deploy.sh` shall tag the image `<short SHA>-dirty` and print `deploying uncommitted changes as <tag>`. (covers `A0.6`)
- **AC-17** WHEN `deploy.sh` builds the image, it shall tag it with the commit's short SHA. (covers `A0.6`)
- **AC-18** WHEN a deploy succeeds, `deploy.sh` shall delete this project's images beyond the 3 newest tags, never one a container uses. (covers `A0.6`)
- **AC-19** IF a long-running service is not healthy within `WAIT_TIMEOUT`, THEN `deploy.sh` shall print `compose ps` and the last 100 log lines of each unhealthy service, leave the containers running and exit 1. (covers `A0.6`)
- **AC-20** IF the external Docker network `trading` does not exist on the target, THEN `deploy.sh` shall create it and continue; it shall never change an existing one (D-5). (covers `A0.6`)
- **AC-21** The `assistant` service shall join `trading` and answer there at `http://assistant:8000` (D-3). (covers `A0.6`)
- **AC-22** The `assistant` service shall publish only its HTTP port, `ASSISTANT_PORT` (default 8100 **[P]**), bound to `127.0.0.1` on every target (D-3). (covers `A0.6`)
- **AC-23** WHEN `./status.sh <target>` runs, it shall print the image tag in use, each service's state and health, the body of `GET /api/health`, each container's last start time in the caller's time zone with its UTC offset, and the disk use of each project volume and of `/`. (covers `A0.6`) *Changed after this spec was done, by `A0-calendar` AC-20, 2026-12-25: `status.sh` also prints the last calendar fetch in the caller's time zone, with a `WARNING calendar` line when it is more than 26 h old or there is none.* *Changed after this spec was done, by `A2-accounts` AC-27 and AC-37, 2026-12-28: `status.sh` also prints the last account poll in the caller's time zone, with a `WARNING accounts` line when the last poll failed or there is none.*
- **AC-24** WHEN `./status.sh <target>` finishes, it shall exit 0 if every long-running service is healthy and 1 otherwise. (covers `A0.6`)
- **AC-25** WHEN `./logs.sh <target> [service] [--since <duration>]` runs, it shall print the last 200 log lines of that service, or of all services, from `--since` if given, and follow new lines. (covers `A0.6`)
- **AC-26** WHEN `./stop.sh <target>` runs, it shall stop every container of the project and remove no volume. (covers `A0.6`)
- **AC-27** The ops scripts shall print each `docker` command to stderr before running it. (covers `A0.6`)
- **AC-28** IF the target file holds a secret (`RESTIC_PASSWORD`, and the keys later specs add), THEN no output of the ops scripts shall contain its value. (covers `A0.6`)
- **AC-29** The repo shall hold `assistant/deploy/targets/local.env.example` and `server.env.example`, each naming every variable the scripts and services read, with secrets left empty, and the server one setting `CHAT_BASE_URL=https://chat.<server-ip>.sslip.io` as a placeholder. (covers `A0.6`)
- **AC-30** WHEN `./asst.sh <target> <arguments>` runs, it shall run `asst <arguments>` against that target's service and store, and exit with `asst`'s exit code. (covers `A0.6`) *Changed after this spec was done, by `A0-account-source` AC-12, 2026-12-25: `asst.sh` also passes the caller's time zone into the service as `ASST_TIMEZONE`, so `asst` shows times in it.* *Changed after this spec was done, by `A1-evals` AC-22, 2026-12-27: `asst.sh` also passes the target's name into the service as `ASST_TARGET`, so `asst eval` names the target in its report's first line.*
- **AC-31** WHEN `asst version` runs, it shall print the same version `GET /api/health` reports. (covers `A0.6`)
- **AC-32** IF the `assistant` service is not running on the target, THEN `./asst.sh` shall exit 1 with a message that names the service and the target. (covers `A0.6`)

### Backups

- **AC-33** WHERE a target file sets `BACKUP_DIR`, the deployed stack shall take a backup once a day at 03:30 Kyiv time (`Europe/Kyiv`) **[P]** into a `restic` repository at `BACKUP_DIR` on the host, outside every Docker volume, also after a reboot or a redeploy (D-4). (covers `A0.6`)
- **AC-34** WHEN a backup runs, it shall store one snapshot holding a consistent copy of the store, which passes `PRAGMA integrity_check` when restored. (covers `A0.6`)
- **AC-35** WHEN a backup succeeds, it shall keep 7 daily, 4 weekly and 6 monthly snapshots and remove older ones, as `B1-run-store` AC-43. (covers `A0.6`)
- **AC-36** IF `BACKUP_DIR` is set and `RESTIC_PASSWORD` is empty, or `BACKUP_DIR` lies inside the target's Docker root folder, THEN `deploy.sh` shall exit non-zero with a message naming the setting, before any image or container changes. (covers `A0.6`)
- **AC-37** WHEN `./backup.sh <target>` runs, it shall take one backup now, print the snapshot ID and the repository size, and exit 0. (covers `A0.6`)
- **AC-38** IF `./backup.sh` fails to take the backup, THEN it shall print the error and exit 1. (covers `A0.6`)
- **AC-39** WHEN `./restore.sh <target> <snapshot|latest> <dir>` runs, it shall restore that snapshot into `<dir>` on the target's host, and the restored store shall pass `PRAGMA integrity_check`; this counts as met only after it has worked once on `server` (`deploy-ops` 5.4). (covers `A0.6`)
- **AC-40** IF `<dir>` is not empty or lies inside a Docker volume, THEN `./restore.sh` shall exit 2 with a message saying it needs an empty folder outside the volumes, and change nothing. (covers `A0.6`)
- **AC-41** IF a scheduled backup fails, THEN it shall log one JSON line with the error, and the next day's backup shall still run. (covers `A0.6`)
- **AC-42** WHEN `./status.sh <target>` runs on a target with `BACKUP_DIR`, it shall print `backup: last <time in the caller's zone with UTC offset>, snapshot <id>, repository <size>`, or `backup: none`. (covers `A0.6`)
- **AC-43** IF the last successful backup is older than 26 h, or there is none on a target with `BACKUP_DIR`, THEN `./status.sh` shall print a line starting `WARNING backup`. (covers `A0.6`)
- **AC-60** WHEN `backtester`'s backup job removes old snapshots, it shall apply `B1-run-store` AC-43's retention (7 daily, 4 weekly, 6 monthly) to all of its snapshots, whichever container took them, those already in its repository included (D-6) **[P]**. (covers `A0.6`)

### Shared proxy

- **AC-44** WHERE the target file of `proxy/` sets `PUBLIC_HOST`, `CHAT_HOST` or both, WHEN `./deploy.sh <target>` runs in `proxy/`, it shall start the proxy publishing ports 80 and 443 on all interfaces with a Let's Encrypt certificate for each host set, redirecting HTTP to HTTPS, print the output of `./status.sh <target>` and exit 0 (D-1). (covers `A0.6`)
- **AC-45** WHEN a request for `CHAT_HOST` reaches the proxy for any path but `/api/health`, the proxy shall pass it to `http://assistant:8000` unchanged, whatever its method and whatever `PUBLIC_ACCESS` says (D-1). (covers `A0.6`) *Changed after this spec was done, by `A1-backtests-in-chat` AC-30 (D-8), 2026-12-26: the webhook path is not passed either; it answers 404 like `/api/health`.*
- **AC-46** IF a request for `CHAT_HOST` reaches the proxy for `/api/health`, THEN the proxy shall answer 404 without passing it to `assistant` (D-1). (covers `A0.6`)
- **AC-47** WHEN a request for `PUBLIC_HOST` reaches the proxy, the proxy shall answer it as `B2-run-viewer` AC-46, AC-47 and AC-57 and `B6-open-access` AC-1 to AC-4 say, passing what they pass to `http://backtester:8000`, whether `CHAT_HOST` is set or not. (covers `A0.6`)
- **AC-48** IF the target file of `proxy/` sets neither `PUBLIC_HOST` nor `CHAT_HOST`, THEN its `deploy.sh` shall exit 1 with a message saying there is no host to serve, and start nothing. (covers `A0.6`)
- **AC-49** IF `PUBLIC_ACCESS` holds a value other than `open`, `read-only` or empty, THEN the proxy's `deploy.sh` shall exit non-zero with a message that names `PUBLIC_ACCESS` and its allowed values, before any image or container changes (as `B6-open-access` AC-5). (covers `A0.6`)
- **AC-50** WHERE the target file of `proxy/` sets `PUBLIC_HOST`, the proxy's `deploy.sh` and `status.sh` shall each print a line `public: open` or `public: read-only` with the mode the proxy serves (as `B6-open-access` AC-6). (covers `A0.6`)
- **AC-51** The proxy's `deploy.sh`, `status.sh`, `logs.sh` and `stop.sh` shall otherwise behave as AC-12 to AC-15, AC-17 to AC-20 and AC-23 to AC-28 say for `assistant`. (covers `A0.6`)
- **AC-52** IF port 80 or 443 is taken on the target's host by a container of another project when the proxy's `deploy.sh` starts the proxy, THEN it shall exit non-zero with a message that names the port and that container, and leave it running. (covers `A0.6`)
- **AC-53** The repo shall hold `proxy/deploy/targets/local.env.example` and `server.env.example`, each naming every variable the proxy's scripts and service read, the server one setting `PUBLIC_HOST=<server-ip>.sslip.io` and `CHAT_HOST=chat.<server-ip>.sslip.io` as placeholders, and each holding an empty `PUBLIC_ACCESS=` line with the comment `B6-open-access` AC-8 asks for. (covers `A0.6`)
- **AC-54** WHEN `backtester`'s `./deploy.sh <target>` runs, it shall run no proxy service and remove a `backtester` proxy container left from an earlier deploy. (covers `A0.6`)
- **AC-55** The repo shall hold `proxy/README.md`, naming what the proxy serves, its target-file variables, its ops scripts, and the order of deploys on a host that runs `backtester`'s old proxy. (covers `A0.6`)

### Server check

- **AC-56** WHEN `./deploy.sh server` has exited 0 in `backtester/`, `assistant/` and `proxy/`, `https://chat.<server-ip>.sslip.io/` shall open with a valid certificate from a machine outside the server, on a desktop browser and on a phone, showing the page of AC-10 with the deployed version. (covers `A0.6`)
- **AC-57** WHEN `./deploy.sh server` has exited 0 in the three projects, `GET https://chat.<server-ip>.sslip.io/api/health` from outside the server shall answer 404, and `nc -zv <server-ip> 8100` from outside shall fail. (covers `A0.6`)
- **AC-58** WHEN `./deploy.sh server` has exited 0 in the three projects with `PUBLIC_ACCESS=read-only`, a run link that `./bt.sh server runs` prints shall open over HTTPS from outside the server, and `POST https://<PUBLIC_HOST>/api/v1/runs` shall answer 405 and `GET https://<PUBLIC_HOST>/api/v1/health` and `/mcp` 404, as before this spec (`B2-run-viewer` AC-52). (covers `A0.6`)

### Agent skills

- **AC-59** The `onion-architecture` skill shall have an `assistant` section naming its layers, the import-linter contract of AC-1, and `assistant/main-spec` 4.1.2 as its module map. (covers `A0.7`)

## 6. Edge cases

- 6.1 `assistant` is not deployed or is down → the proxy answers 502 for `CHAT_HOST`, and `PUBLIC_HOST` is unaffected (AC-47); the same the other way round when `backtester` is down.
- 6.2 `assistant` is deployed before `backtester` on a target → its deploy creates `trading` (AC-20); `backtester`'s later deploy finds it and leaves it as it is (ARCH-6.11).
- 6.3 `backtester` is down or not deployed → `assistant` stays healthy and reports `backtester` `unreachable` (AC-7).
- 6.4 `assistant`'s `BACKUP_DIR` is the same folder as `backtester`'s → `restic` refuses the other project's repository, the backup fails loudly (AC-41) and `status.sh` warns (AC-43); the `.env.example` comments name a folder of its own per project.
- 6.5 The container reaches its memory limit (7.1) → the kernel kills it and the restart policy starts it again; `status.sh` shows the new start time.
- 6.6 The disk is full → store writes fail, `GET /api/health` answers 503 (AC-6) and `status.sh` prints `WARNING disk` as `backtester`'s does above 85 %.
- 6.7 A request for `CHAT_HOST` names the health path in another case, with a trailing slash or percent-encoded → the proxy matches the cleaned, case-insensitive path and answers 404 (AC-46).
- 6.8 sslip.io does not resolve → the public addresses are unreachable and certificate renewal waits; the risk already accepted for `PUBLIC_HOST` (`B2-run-viewer` D-2).
- 6.9 `./asst.sh` gets arguments with spaces or shell characters → they reach `asst` as separate arguments, never through a shell.
- 6.10 `./stop.sh` in `backtester/` or `assistant/` → only that app goes offline; the other's address keeps working (D-1). `./stop.sh` in `proxy/` → both public addresses go offline; the apps keep running and stay reachable through the SSH tunnel.
- 6.11 First deploy on a host where `backtester`'s old proxy runs → the proxy's `deploy.sh` stops with AC-52 until `backtester`'s deploy has removed it (AC-54); public run links are offline between the two deploys, and the new proxy obtains its certificates again (`proxy/README.md`, AC-55).
- 6.12 `PUBLIC_ACCESS` or `CHAT_HOST` left in `backtester`'s target file → ignored by `backtester`; only the proxy's target file sets them.

## 7. Non-functional requirements

- 7.1 Resources: the `assistant` container runs with a memory limit of 512 MiB **[P]** on every target, since the server's 3.3 GiB are shared with the MT5 terminal under Wine and `backtester`'s services. *Changed after this spec was done, by the server upgrade (founder, 2026-12-26): the server has 8192 MB (`B0-deploy-skeleton` 1.4); the limit stays 512 MiB.*
- 7.2 Security: the target file is `chmod 600` and git-ignored; no secret is in the image or its build context; the container runs as a non-root user; nothing but `ASSISTANT_PORT` on `127.0.0.1` is published (AC-22).
- 7.3 Observability: logs are JSON lines on stdout and stderr, kept by Docker with the host's log limits (`deploy-ops` 2.6, 2.8).
- 7.4 Check speed: `./check.sh` in `assistant/` finishes within 30 s **[P]** on the founder's machine, so it stays the fast gate.

## 8. Inputs (provenance)

- 8.1 Target files `assistant/deploy/targets/<target>.env` and `proxy/deploy/targets/<target>.env` — [deterministic: target files, read as `KEY=VALUE` lines]
- 8.2 Image tag — [deterministic: git commit SHA]
- 8.3 Deploy, status and backup patterns — [reused: `B0-deploy-skeleton`, `B1-run-store`, skill `deploy-ops`]
- 8.4 The proxy's rules for `PUBLIC_HOST` — [reused: `backtester`'s Caddyfile and proxy tests, `B2-run-viewer` D-2, `B6-open-access` D-1]
- 8.5 TLS certificates for `PUBLIC_HOST` and `CHAT_HOST` — [external: Let's Encrypt, one order per host on the proxy's first deploy and a renewal about every 60 days, made by Caddy]
- 8.6 `chat.<server-ip>.sslip.io` — [external: sslip.io DNS, one lookup per client and per certificate order]
- 8.7 `backtester` reachability — [reused: `backtester` REST v1 read that needs no MT5, one request per `GET /api/health`; never `GET /api/v1/health`, which reads the MT5 bridge]

## 9. Untrusted inputs

- 9.1 Requests from the internet to `CHAT_HOST` — the proxy passes them on unchanged (AC-45); in this spec the service serves only static files and `GET /api/health` (kept private by AC-46); no request text is logged (AC-9). `A0-runtime` adds what needs a login.
- 9.2 Target file values — read as `KEY=VALUE` lines, never run as shell code (as `B0-deploy-skeleton` 9.3).
- 9.3 `./asst.sh` arguments — passed to `asst` as an argument list, never through a shell (6.9).
- 9.4 `backtester`'s answer to the reachability read — only its status code is used; its body is not parsed or shown.

## 10. Decisions

- **D-1** A shared proxy project, `proxy/` at the repo root, owns ports 80 and 443 on a target: one Caddy service that serves `PUBLIC_HOST` for `backtester` with `B2-run-viewer` D-2's allowlist and `B6-open-access` D-1's modes, unchanged, and `CHAT_HOST` for `assistant`, passing every request but `/api/health` (founder, 2026-12-25). It reaches both apps over `trading`; `PUBLIC_HOST`, `PUBLIC_ACCESS` and `CHAT_HOST` live in its target file, and `backtester` keeps `PUBLIC_HOST` only for its `api`'s MCP host check and `WEB_BASE_URL`. It has its own compose file, `deploy.sh`, `status.sh`, `logs.sh` and `stop.sh`, and is a project of `.claude/sdd.json` with its own check. `implement` updates ARCH-1, ARCH-6.10, ARCH-6.11 and the root `CLAUDE.md`'s "Where things live". Why: neither app's stop or failed deploy takes the other's address down, and one project owns the host's public ports and certificates. Accepted cost: a third deploy and target file; on the move, public run links are offline between two deploys and certificates are issued again. Rejected: a second site on `backtester`'s proxy — the chat would depend on `backtester`'s deploys and stops; the chat under a path of `PUBLIC_HOST` — one origin with the public `backtester` UI weakens the login cookie's isolation; a Caddy per app on other ports — Let's Encrypt cannot issue for them.
- **D-2** The chat's address is `chat.<server-ip>.sslip.io` (founder, 2026-12-24). Why: sslip.io resolves subdomains of the IP, so no domain is needed, as for `PUBLIC_HOST`. Rejected: buying a domain now — nothing to sell yet (BIZ-11).
- **D-3** **[P]** On `trading`, the `assistant` service answers at `http://assistant:8000`; on the host it publishes only `ASSISTANT_PORT` (default 8100) on `127.0.0.1`. The name and port are a contract for the proxy and, from block 5, `backtester`'s `AGENTS_WEBHOOK_URL`. Why: `api` and `worker` are taken on `trading` (root `INSIGHTS.md`, 2026-12-13), and 8000 is `backtester`'s host port. Rejected: publishing on `0.0.0.0` — Docker's rules bypass ufw (`deploy-ops` 4.1).
- **D-4** **[P]** `assistant` has its own `backup` service and its own `restic` repository at its own `BACKUP_DIR`, with its own password, at 03:30 Kyiv time. Why: each project deploys and restores alone (ARCH-1.6), and 03:30 keeps it off `backtester`'s 03:00 run. Rejected: one repository for both projects — couples their passwords and deploys.
- **D-5** **[P]** The `deploy.sh` of `assistant` and of `proxy/` creates the external network `trading` when it is missing and never changes it, as `backtester`'s does. `implement` updates ARCH-6.11. Why: each project can then be deployed alone and in any order, on `local` too. Rejected: failing until `backtester` is deployed — a dependency the skeleton does not need.
- **D-6** **[P]** restic records the container's ID as a snapshot's host, and `forget` groups snapshots by host and paths by default, so each recreated `backup` container and each `./backup.sh` one-off container formed its own group, and retention never pruned across them: `B1-run-store` AC-43 has not held on the server. Each project's job passes a fixed host to `restic backup` (`--host backtester`, `--host assistant`) and runs `forget` on all of its repository's snapshots as one group (`--group-by ''`, no `--host` filter). So `backtester`'s snapshots that older containers took, and those with an older set of backed-up paths (before `saved_dir` was added on 2026-12-13), are pruned on the first backup after the deploy (AC-60), and AC-35 keeps holding for `assistant` after its backed-up paths change. One group is safe because each project has its own repository (D-4). Found in review rounds 1 and 3 (code-reviewer probes with restic 0.18.1). Why: one retention group per project's repository is what AC-43 and AC-35 mean. Rejected: `--host backtester` on `forget` — it would never prune the snapshots already taken under container IDs. Rejected: `--group-by paths` — a change of the backed-up paths starts a new group, and the old group's snapshots are never pruned (restic 0.18.1 probe, review round 3).

## 11. Open questions

_None._
