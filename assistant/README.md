# assistant

The AI assistant for prop-firm traders: a FastAPI service with a web chat app (`web/`) and the `asst` admin command line. Traders log in and chat with Claude through its own agent loop; chats and a usage ledger of every model call are kept in SQLite, per trader.

It runs apart from `backtester` and reaches it only over the network. Design: `../docs/specs/assistant/main-spec.md`; skeleton spec: `../docs/specs/assistant/A0-skeleton/spec.md`.

## Specs

| Feature | Spec |
|---|---|
| Skeleton: package, deploy, store, backup | [A0-skeleton](../docs/specs/assistant/A0-skeleton/spec.md) |
| Runtime: login, web chat, model calls, usage ledger | [A0-runtime](../docs/specs/assistant/A0-runtime/spec.md) |
| Account source spike: traders' MT5 accounts read through Myfxbook | [A0-account-source](../docs/specs/assistant/A0-account-source/spec.md) |
| Economic calendar: Forex Factory's weekly feed, fetched daily | [A0-calendar](../docs/specs/assistant/A0-calendar/spec.md) |
| Backtests in chat: `backtester` tools, result cards, report-backs | [A1-backtests-in-chat](../docs/specs/assistant/A1-backtests-in-chat/spec.md) |
| Settings: the trader's profile, own instructions, model and effort picker | [A1-settings](../docs/specs/assistant/A1-settings/spec.md) |
| Chat restyle: block 1's screens to the approved chat design | [A1-chat-restyle](../docs/specs/assistant/A1-chat-restyle/spec.md) |
| Runtime limits: monthly budget per trader, 500-round ceiling, compaction of long chats | [A1-runtime-limits](../docs/specs/assistant/A1-runtime-limits/spec.md) |
| Autonomous analysis: code execution, wake-ups on marked jobs, the parameter-search method | [A1-autonomous-analysis](../docs/specs/assistant/A1-autonomous-analysis/spec.md) |
| Behaviour evals: fixed conversations graded for numbers, language, tone and isolation | [A1-evals](../docs/specs/assistant/A1-evals/spec.md) |
| Accounts: traders' MT5 accounts linked, polled every 15 min and offered to the assistant | [A2-accounts](../docs/specs/assistant/A2-accounts/spec.md) |
| Discipline: rules over traders' trades, flags, and trade reviews in two review chats | [A2-discipline](../docs/specs/assistant/A2-discipline/spec.md) |
| Challenge guard: challenge rules per account and drawdown warnings in Discipline alerts | [A2-challenge-guard](../docs/specs/assistant/A2-challenge-guard/spec.md) |
| Morning brief: the day's calendar and the platform's demo runs on trading days, and `get_calendar` | [A3-morning-brief](../docs/specs/assistant/A3-morning-brief/spec.md) |
| Reminders: market dates in the morning brief, `get_market_dates`, and warnings before high-impact news | [A3-reminders](../docs/specs/assistant/A3-reminders/spec.md) |
| Push: the installable chat app and notifications for messages the assistant sends first | [A3-push](../docs/specs/assistant/A3-push/spec.md) |

## API

- `GET /` — the chat app, built from `web/`.
- `GET /api/health` — `{"status", "version", "db", "backtester", "calendar_fetched", "accounts_polled", "accounts_poll_error", "event_cursor", "events_read", "event_feed"}`; 503 when the store cannot be written. An unreachable `backtester` is reported and stays 200. `event_cursor` is the last `backtester` event handled (null before the first start's catch-up), `events_read` the UTC time of the last read of the event feed to its end, `event_feed` `ok` or `unreachable` (A1-backtests-in-chat AC-32). `accounts_polled` is the UTC time of the last successful account poll or null, `accounts_poll_error` null or why the last poll failed (A2-accounts AC-26).
- `POST /api/webhooks/backtester` — `backtester`'s webhook: answers 204 with no session or `Origin`, never reads the body and only wakes the reader of `backtester`'s event feed, which also reads it every 30 s. Set `AGENTS_WEBHOOK_URL=http://assistant:8000/api/webhooks/backtester` in `backtester`'s target file; the proxy answers 404 for this path on the public address, as for `/api/health`.
- `GET /api/version` — `{"version"}`, read by the chat page.
- `/api/login`, `/api/logout`, `/api/me`, `/api/chats…` and `/api/events` — the login and the chat app's API (A0-runtime); every chat route needs the `session` cookie, and every `POST` an `Origin` equal to `CHAT_BASE_URL`'s.

On the `trading` Docker network the service answers at `http://assistant:8000`. On the host it listens only on `127.0.0.1:${ASSISTANT_PORT}`; the public address is served by the `proxy` project. To reach the server's port: `ssh -L 8100:127.0.0.1:8100 <SSH_TARGET>`.

## Commands

- Install: `uv sync` · `npm ci` in `web/`
- Test: `uv run pytest` · on a real Docker daemon: `uv run pytest -m docker` (deploys a separate `assistant-test` stack and removes it) · against Anthropic, which costs money: `ANTHROPIC_API_KEY=… uv run pytest -m paid`
- Lint and format: `uv run ruff check --fix . && uv run ruff format . && uv run lint-imports`
- Checks: `./check.sh` (fast) or `./check.sh --full` (adds the browser tests; needs Chromium once: `cd web && npx playwright install chromium`)
- Chat app, in `web/`: `npm run dev` (proxies `/api` with the `Origin` of `CHAT_BASE_URL` from the shell, default `http://localhost:8100`) · `npm run check` · `npm run build` · `npm run e2e` (browser tests on the built app; screenshots in `web/e2e/screenshots/`)
- Admin (run on a target with `./asst.sh <target> …`):
  - `asst version` prints the deployed version
  - `asst trader add <id>`, `asst trader set-password <id>` (asks for the password twice; ends the trader's sessions), `asst trader set-user-profile <id> <profile-id>`, `asst trader set-budget <id> <usd|default>` (the trader's monthly budget; prints this month's spend)
  - `asst usage --from YYYY-MM-DD --to YYYY-MM-DD` sums the usage ledger per trader and purpose
  - `asst notify <trader-id> <text>` adds a notice to the trader's latest chat
  - `asst account list` lists the MT5 accounts on our Myfxbook login and the trader each is linked to; `asst account probe <id> [--from YYYY-MM-DD --to YYYY-MM-DD]` prints one account's state, open positions and history, read-only; `asst account add <trader-id> <id> [--zone <IANA>]` links an account to a trader and stores its first read; `asst account set-zone <id> <IANA|none>` sets the broker zone; `asst account remove <id>` unlinks it and deletes its stored data; the service polls every linked account every 15 min ([guide](../docs/guides/account-source.md))
  - `asst calendar fetch` fetches the economic calendar now; `asst calendar list [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--impact <level>]` prints the stored events; the service also fetches it daily ([guide](../docs/guides/calendar-source.md))
  - `asst isolation-check` checks that one trader cannot reach another's chats; `deploy.sh` runs it on every deploy
  - `asst eval [--only <name>]` runs the behaviour evals in `evals/` as the test traders `eval-a` and `eval-b` and prints the report; it spends money (stops starting conversations past $5) and is never part of `deploy.sh`

## Ops scripts

`<target>` is `local` or `server`. Each prints every `docker` command before running it.

| Script | What it does |
|---|---|
| `./deploy.sh <target>` | Builds the image on the target's daemon, starts the services, waits until they are healthy, runs `asst isolation-check`, prunes old images and prints the status. A failed isolation check exits non-zero and leaves the new version up. A target other than `local` needs a clean git tree. It refuses, before any change, a target file without `CHAT_BASE_URL`, `MODEL_PROVIDER`, `MODEL`, `TRADER_MONTHLY_BUDGET_USD` or the provider's key, and `MODEL_PROVIDER=openrouter` on any target but `local`. |
| `./status.sh <target>` | Image tag, service state and health, `/api/health`, start times, disk use, last backup, last calendar fetch, last account poll. Exits 1 unless every service is healthy. |
| `./logs.sh <target> [service] [--since 1h]` | The last 200 log lines, then follows. |
| `./stop.sh <target>` | Stops every container of the project. Data stays. |
| `./asst.sh <target> <arguments>` | Runs `asst <arguments>` in the running `assistant` service. |
| `./backup.sh <target>` | Takes one backup now. |
| `./restore.sh <target> <snapshot\|latest> <dir>` | Restores a snapshot into an empty folder on the target's host, outside the Docker volumes, and checks the database. |

## Target files

Copy `deploy/targets/<target>.env.example` to `<target>.env` and `chmod 600` it. It is git-ignored, read as `KEY=VALUE` lines and never run as shell code.

| Variable | Meaning |
|---|---|
| `DOCKER_CONTEXT` | Docker context of the target; `default` for `local`. Created on the first deploy to another target. |
| `SSH_TARGET` | `~/.ssh/config` alias of the host; unused on `local`. |
| `WAIT_TIMEOUT` | Seconds `deploy.sh` waits for healthy services (default 300). |
| `ASSISTANT_PORT` | Port on `127.0.0.1` (default 8100). |
| `CHAT_BASE_URL` | The chat's public address. Every `POST` must come from its origin, and the session cookie is `Secure` when it is HTTPS. |
| `MODEL_PROVIDER` | `anthropic`, or `openrouter` on `local` only. |
| `MODEL` | The default model ID, e.g. `claude-sonnet-5-6`; a trader's own choice overrides it. An Anthropic model needs a row in `config/prices.json`: `"<model ID>": {"name", "efforts", "input", "output", "cache_read", "cache_write"}`, prices in USD per million tokens; its rows are the chat's model menu, `efforts` its effort menu. |
| `TRADER_MONTHLY_BUDGET_USD` | The default monthly budget per trader in USD, e.g. `200`; `asst trader set-budget` overrides it per trader. Required: the service and `deploy.sh` refuse to start without it. |
| `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | The chosen provider's key. Compose reads these, `CHAT_BASE_URL`, `MODEL_PROVIDER`, `MODEL` and `TRADER_MONTHLY_BUDGET_USD` only from the target file, never from the deploying shell. |
| `BACKUP_DIR` | Folder on the target host for the backup repository, outside the Docker volumes; empty turns backups off. Give each project its own folder and password: each job's retention prunes every snapshot in its repository. |
| `MYFXBOOK_EMAIL`, `MYFXBOOK_PASSWORD` | Our Myfxbook login for `asst account`; empty, only those commands fail. Single-quote the password: compose reads a `$` in an unquoted value as a variable. |
| `EVAL_JUDGE_PROVIDER`, `EVAL_JUDGE_MODEL` | The tone judge of `asst eval`: provider (`openrouter` when empty, or `anthropic`) and model ID, e.g. `anthropic/claude-haiku-5.5`; on every target. `OPENROUTER_API_KEY` serves the judge; without a usable judge the eval exits 2. |
| `RESTIC_PASSWORD` | The repository's password; required with `BACKUP_DIR`. Keep a copy off the server: without it the backups cannot be read. |

The service itself also reads `ASSISTANT_DB`, `APP_VERSION`, `BACKTESTER_URL` and `ASSISTANT_WEB_DIST`; the image and compose file leave their defaults or set them. `asst` reads `ASST_TIMEZONE`, which `asst.sh` sets to the caller's time zone (UTC when empty or unknown). `asst.sh` also sets `ASST_TARGET` to the target's name, which `asst eval` prints in its report.

## Backups

With `BACKUP_DIR` set, the `backup` service takes one snapshot of the database a day at 03:30 Kyiv time and keeps 7 daily, 4 weekly and 6 monthly ones.

A restore into `<dir>` puts the database at `<dir>/tmp/backup/db/assistant.sqlite3`. To use it, stop the stack, replace the database in the `assistant_db` volume with that file and delete any `-wal` and `-shm` files next to it.
