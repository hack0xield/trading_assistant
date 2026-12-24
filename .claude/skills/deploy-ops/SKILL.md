---
name: deploy-ops
description: How backtester and assistant are deployed to the local and server targets and kept running there — Docker Compose files, Dockerfiles, deploy.sh, status.sh, logs.sh, stop.sh and bt.sh, Docker contexts over SSH, health checks, restart and log settings, the MT5 container under Wine, secrets, ports and firewall, backups, rollback and the server bootstrap script. Use when writing or changing any of these, when specifying or planning a deploy item (B0.7, A0.6, ARCH-6.8, B1.30, B5.4), when a deploy fails, or when a service on a target is down, restarting or filling the disk. Overrides generic Kubernetes, Swarm, registry or CI/CD advice.
---

# Deploy and keep running

The contract is ARCH-6: one command per target, targets are files, Docker contexts over SSH, no registry. This skill says how to build that so it stays up unattended. Rules marked **[P]** are proposals: a spec may decide otherwise, and its decision wins. Copy-ready shapes: [TEMPLATES.md](TEMPLATES.md).

## Model

- **1.1** Each project (`backtester`, `assistant`) has one `compose.yaml` with a fixed `name:`, used by every target. Targets differ only in `deploy/targets/<target>.env`, plus an optional `compose.<target>.yaml` override when a value can't be a variable.
- **1.2** The scripts sit in the project root: `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh` and `bt.sh` (7.5), each taking `<target>`. They pick the Docker context from the target file and run `docker --context <ctx> compose ...`. Nothing runs by hand on the server except the bootstrap script.
- **1.3** `local` uses the `default` context. Any other target uses an SSH context (`docker context create <target> --docker host=ssh://<user>@<host>`); `deploy.sh` creates it when it's missing.
- **1.4** Images build on the target's daemon through the context. The app image is tagged with the git short SHA (`backtester-app:<sha>`), the `mt5` image with the short git tree hash of `mt5bridge/` (`backtester-mt5:<tree>`), so a commit that doesn't touch `mt5bridge/` never restarts the terminal (B0-deploy-skeleton D-2). Services run a `current` tag that `deploy.sh` moves to the deployed one; `build.tags` adds the versioned tag. Old images stay on the host for rollback without a registry.
- **1.5** Everyday development runs outside Docker (`uv run`, `npm run dev`). `./deploy.sh local` checks the real image and compose file before a server deploy.

## deploy.sh steps

1. Preflight: the target file exists; the git tree is clean (otherwise refuse on any target but `local`, which tags `<tag>-dirty` and says so, B0-deploy-skeleton D-9); the context reaches the daemon (`docker --context <ctx> info`); a compose command reads the target file, so a missing variable stops the deploy before any image moves. The real target file lags its `.env.example` (`local.env` had no `RUN_MEMORY_MIB`, and `worker` restart-looped on the empty value): before deploying a service that needs a new variable, diff the target file's keys against the example.
2. Images: a clean tag already on the target is reused with `docker tag <repo>:<tag> <repo>:current`; a missing or dirty one is built with `compose build <service>` and `APP_TAG`/`MT5_TAG` set. `up` runs without them, so an unchanged service keeps its container. `up` doesn't recreate a container when only `build:` (args, tags) changes, and a fully cached `compose build` gives the same image ID, so `mt5` keeps running when its `-dirty` tag is rebuilt.
3. Start: `compose up -d --remove-orphans --wait --wait-timeout <s>`. `--wait` blocks until every service with a health check is healthy, so a broken release fails the deploy instead of passing it. `--remove-orphans` never removes a container whose profile is now off; `compose rm -s -f <service>` does.
4. On failure: print `compose ps`, the last 100 log lines of each unhealthy service, and the rollback command with the SHA from step 1 (6.3). Exit non-zero.
5. On success: prune this project's images, keeping the last 3 tags of each and never one a container uses, plus the project's untagged leftovers. The running image's tag is the deployed one, so no state file is needed.
6. Print status: the same output as `status.sh`.

## Keep it running

- **2.1** Every long-running service: `restart: unless-stopped`, `init: true`, exec-form `CMD`, a `healthcheck`. One-off jobs (migrations, backups): `restart: "no"`.
- **2.2** Docker never restarts a container just because it is unhealthy; restart policies act only on exit. So a process that can't do its job must exit, and the policy restarts it: the bridge exits when it loses the terminal for good, the app exits when its database can't open. Add an `autoheal` container only if a real hang shows up that the process can't detect itself.
- **2.3** Health checks test the job, not the process: `app` calls its own `/api/v1/health`; `mt5` runs `mt5-check`, which reads the terminal's account directly, not through the bridge, so a bridge bug can't mark a logged-in terminal unhealthy; the bridge exits when it loses the terminal (2.2) (`B0-mt5-bridge` D-8). Give Wine and the terminal a long `start_period` (about 120 s) with a short `start_interval`.
- **2.4** `depends_on: { mt5: { condition: service_healthy, restart: true } }` on services that need the bridge, so they start after it and restart with it. Code still retries the bridge on its own: after startup, `depends_on` no longer protects anything.
- **2.5** `stop_grace_period` is longer than the slowest clean shutdown: about 30 s for `live` (B3.5), 60 s for `mt5` so the terminal flushes its data. Code handles SIGTERM.
- **2.6** The host survives reboots and Docker upgrades: `systemctl enable docker`; `/etc/docker/daemon.json` sets `"live-restore": true` and the `local` log driver with size limits ([TEMPLATES.md](TEMPLATES.md)). The default `json-file` driver never rotates and fills the disk. Log settings apply only to containers created after the change.
- **2.7** Containers run in UTC (`TZ=UTC`), and the host syncs its clock (`timedatectl` shows `System clock synchronized: yes`). Bar times and order times depend on it (ARCH-7.6).
- **2.8** Logs go to stdout and stderr as JSON lines; Docker keeps them. No log files inside containers.

## MT5 container

- **3.1** One `mt5` service, never scaled: no `replicas` or `--scale` (ARCH-3.1). Set `container_name` so a second copy can't start.
- **3.2** Inside it, one supervisor (`supervisord` or `s6-overlay`) runs Xvfb, the terminal and the bridge, and restarts any of them that exits. When the supervisor gives up, the container exits and Docker restarts it (2.2).
- **3.3** The Wine prefix and the terminal's data folder live in a named volume, so a restart doesn't reinstall or log in again from scratch.
- **3.4** The bridge port stays on the compose network: other services reach it as `mt5:<port>`. It is never published. A VNC or noVNC port for debugging is published on `127.0.0.1` only, and reached through an SSH tunnel.
- **3.5** The demo login, password and server come from the target file. The health check also reports the account type, so a non-demo login shows up as unhealthy before any live run starts (ARCH-7.2).

## Network, ports and secrets

- **4.1** Published ports bind to `127.0.0.1` (`"127.0.0.1:8000:8000"`). Docker writes its own iptables rules, so a port published on `0.0.0.0` is open to the internet even when ufw says it is blocked.
- **4.2** The founder reaches the server's API and MCP through an SSH tunnel (`ssh -L 8000:127.0.0.1:8000 <alias>`), since there is no login (ARCH-5.2) and anyone who reaches the UI can start live runs (ARCH-6.10, B0-deploy-skeleton D-3). Tailscale or public access is decided by the B2 spec that serves the web UI; public access for run links (ARCH-5.4) would need Caddy with HTTPS in front, and a spec decision on what stays private.
- **4.3** Test exposure from another machine (`nc -zv <public-ip> <port>`), never from the server itself.
- **4.4** The target file is `chmod 600` and git-ignored. Each service gets only its own variables, listed in `environment:` with `${VAR:?}` so a missing one stops the deploy. Never pass the whole target file to a container with `env_file:`, since it also holds SSH settings and other services' secrets.
- **4.5** Never print `docker compose config` output in scripts or logs: it shows every secret with its value.

## Data and backups

- **5.1** Persistent data lives in named volumes (ARCH-6.6), never inside an image or in bind mounts to paths on the dev machine. Through an SSH context, a bind-mount path refers to the server's disk, not the laptop's. Compose without Swarm also turns a `configs:` or `secrets:` `file:` into a bind mount: the proxy failed with `bind source path does not exist`, after `up` had already stopped `api`. Bake such files into an image (`dockerfile_inline`, a context with its own `.dockerignore`).
- **5.2** Never run `compose down -v`, `docker volume prune` or `docker system prune --volumes` on a target. `stop.sh` runs `compose stop` (or `down` without `-v`).
- **5.3** **[P]** Back up SQLite with `sqlite3 <db> ".backup <file>"` or `VACUUM INTO`, run inside the container on a schedule; never copy the live file. Back up run folders and datasets as files. Back up the Parquet cache too: the broker may stop serving old history (B0.5), so the cache can't always be fetched again.
- **5.4** A daily `restic` job keeps snapshots in a repository at `BACKUP_DIR` on the server's own disk, outside the Docker volumes, until the founder picks an off-server destination; that move changes only the repository setting in the target file (`B1-run-store` D-7). A backup counts only once a restore has been tried into a scratch folder. On restore, delete any stale `-wal` and `-shm` files next to the database first.
- **5.5** `status.sh` shows disk use of each volume and of `/`; B5.4 alerting builds on it.

## Rollback and changes to data

- **6.1** Database migrations are forward-only and backward-compatible for one release: add columns and tables first, remove them a release later. Otherwise a rollback can't run against the newer database.
- **6.2** Take a backup (5.3) before a deploy that migrates.
- **6.3** **[P]** Rollback: `./deploy.sh <target> --ref <sha>` checks out that SHA, reuses its image if it's still on the host, and runs steps 3–6. It never restores data unless asked.

## Server bootstrap (ARCH-6.8)

An idempotent `deploy/bootstrap.sh <target>`, run from the founder's machine: it copies itself to the host and runs there with `sudo` over `ssh -t`. It is safe to run again.

1. The SSH user of the target file (`trading` on the server, B0-deploy-skeleton D-7) has the founder's SSH key and is in the `docker` group; the script refuses to turn off password login when the user has no key. That group is root-equivalent, so the key is the server's real lock.
2. sshd: key login only, no root login, no passwords.
3. ufw: deny incoming, allow SSH; 80 and 443 only if 4.2 chose public access. Use the provider's cloud firewall too if it has one: it applies before Docker's rules. The server's Vultr Firewall Group allowed only SSH, so 80/443 never reached the host whatever ufw said: a new public port needs a rule in the group too, then a rerun of `bootstrap.sh` (B2-run-viewer AC-45, AC-49).
4. `unattended-upgrades` for security updates, with no automatic reboot. Reboots happen by hand, outside trading hours.
5. Docker Engine and the compose plugin from Docker's apt repository, `daemon.json` (2.6), `systemctl enable --now docker`.
6. Swap of at least 2 GB if RAM is under 8 GB: Wine and the terminal spike at start.
7. Clock sync on (2.7).

## Ops scripts

- **7.1** `status.sh <target>`: the deployed SHA (the image tag), `compose ps` with health, the health endpoint's body, the last restart time of each container in the caller's local time zone with its UTC offset (B1-walking-skeleton AC-45), and disk use.
- **7.2** `logs.sh <target> [service] [--since 1h]`: `compose logs -f --tail 200`.
- **7.3** `stop.sh <target>`: stops everything; data stays (5.2).
- **7.4** All the ops scripts are `bash` with `set -euo pipefail`, read the target file the same way, and print the command they run before running it. Compose interpolation prefers a variable from the caller's shell over `--env-file`, so an exported `RESTIC_PASSWORD` or `BACKUP_DIR` silently overrides the target file; the scripts don't guard against it.
- **7.5** `bt.sh <target> <bt arguments>`: `compose run --rm app bt …` on that target, with `BT_TIMEZONE` set to the caller's machine time zone, so `bt` shows the caller's local time (B1-walking-skeleton AC-43, D-1). Without a known zone it says so and `bt` shows UTC. SIGTERM to `bt.sh` (exit 143) stops only the compose client: the `backtester-app-run-*` container keeps running the run, so `docker --context <ctx> stop` it (`ps --filter name=backtester-app-run`).

## Done and debugging

- **8.1** A deploy is done when `deploy.sh` exited 0 and `status.sh` shows every service healthy on that target. A stage is done only when this holds on `server` (ARCH-2.5).
- **8.2** A service in a restart loop: `logs.sh <target> <service> --since 10m`, then `docker --context <ctx> inspect <container> --format '{{json .State.Health}}'`. Exit 137 means it was killed: either memory ran out (`dmesg` on the host) or it didn't stop within `stop_grace_period`.
- **8.3** Slow or flaky SSH contexts: add `ControlMaster auto`, `ControlPath ~/.ssh/cm-%r@%h:%p` and `ControlPersist 10m` to the host's entry in `~/.ssh/config`. The Docker CLI opens a new SSH connection for each call.
- **8.4** A build sends its context over SSH: keep `.dockerignore` tight (`.venv`, `node_modules`, `data/`, `runs/`, `.git`, `deploy/targets/*.env`).
- **8.5** Record what you confirm on a real target with the `engineering-insights` skill, in that project's `INSIGHTS.md`; server-wide findings go in the root one.

## Don't

- Put Kubernetes, Swarm, a registry or CI deploys in place of ARCH-6 without a spec decision.
- Use `latest` tags for base images: pin a version, or a digest for images like `uv`.
- Edit files or run `docker` commands on the server by hand in place of a script; fix the script.
- Run a second MT5 terminal anywhere, for any target or test.
