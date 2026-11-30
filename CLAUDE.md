# Trading Assistant v2: agent map

A multi-user AI assistant for prop-firm traders, offering pattern alerts, market context, discipline coaching and backtests. It is built as standalone Python projects: `backtester` comes first, then `agents` on OpenClaw.

## Stack
Python 3.12 · uv · ruff · pytest · pydantic · FastAPI · MCP · SQLite · Docker Compose · MetaTrader 5 (under Wine) · OpenClaw.
Pin versions in each project's `pyproject.toml`, not here.

## Where things live
- `backtester/`: MT5 access, strategy runner (historical backtests and live demo), HTML reports, REST API and MCP.
- `backtester/strategies/<type>/<name>.json`: strategy configs. Each strategy type is one Python class with a pydantic schema.
- `agents/`: the OpenClaw assistant. It reaches `backtester` only through the API/MCP.
- `<project>/deploy/targets/<target>.env`: per-target deploy settings and secrets (git-ignored).
- `docs/business/`: requirements (`business-spec.md`, `backtester-spec.md`) and `glossary.md`. `docs/dev/`: roadmap with stage status (`dev-plan.md`), project plans and dev specs. `docs/dev/architecture.md`: architecture overview with diagrams. `docs/guides/`: how-to guides for traders and admins. `docs/decisions/`: ADRs. Conventions: `docs/README.md`.
- `docs/original_context/promt.txt`: the founder's original brief, in Russian.
- `.claude/agents/`: subagents (`researcher`, `implementer`, `reviewer`) and the flow per dev spec (`README.md`). `.claude/skills/`: project skills and when each applies (`README.md`).

## Commands
There is no root workspace, so `cd backtester` or `cd agents` first.
- Install: `uv sync` · test: `uv run pytest` · lint and format: `uv run ruff check --fix . && uv run ruff format .`
- Deploy and ops: `./deploy.sh <target>` · `./status.sh <target>` · `./logs.sh <target>` · `./stop.sh <target>` (`<target>` is `local` or `server`)
- Backtest: `uv run bt run strategies/<type>/<name>.json --from YYYY-MM-DD --to YYYY-MM-DD`
- If a script doesn't exist yet, build it as `docs/dev/dev-plan.md` §3 describes. Don't invent another workflow.

## Rules
- **Never commit, merge or push until the founder asks in the current message.** The main session creates feature branches itself; other git writes wait for the founder too. Subagents run read-only git only (`status`, `diff`, `log`, `show`, `blame`, `branch --show-current`). A hook in `.claude/settings.json` asks for approval before git writes.
- **`backtester` follows Onion Architecture**: dependencies point inward to the core; ports only where two real implementations exist. Use the `onion-architecture` skill. Move this line to `backtester/CLAUDE.md` once it exists.
- **Each feature gets its own git branch**, which the main session creates when work starts (a dev spec names it in `Branch:`), unless the user says otherwise.
- Write docs, specs, code and comments in English, even when the user writes in Russian.
- Specs are short numbered items (3.1, 3.2…) grouped by topic, with no intros, rationale or version tables. Mark Claude's proposals **[P]**.
- Business and technical topics go in separate docs: `docs/business/` vs `docs/dev/`.
- Write each requirement once; elsewhere cite its ID (`BIZ-3.1`, `BTS-1.18`, `B1.27`, `ADR-0002`). Never renumber items; mark removed ones *Dropped*. Details: `docs/README.md`.
- Subagents never edit requirement docs (`docs/business/`, `docs/decisions/`, `dev-plan.md`, the project plans, dev specs); they propose changes. Exceptions: the `implementer` sets its spec's `Status:` and `Dirty before start:` lines and markers; the `reviewer` writes its spec's Open findings, the to-do list that sends work back (`docs/README.md` 7.8). The `reviewer` also updates the result docs (architecture, guides, project READMEs). The main session and the `implementer` write `INSIGHTS.md`. Details: `docs/README.md` 3.4–3.6.

## Gotchas
- **There is only one MT5 terminal on the server.** It is logged in to one demo account and is also the source of historical data. Never design per-user or per-account terminals. Watching traders' own accounts needs a separate source, such as a cloud MT5 API.
- Read history from the local Parquet cache and fetch only what's missing. Don't overload the single MT5 instance.
- The official `MetaTrader5` package is Windows-only. It runs inside Wine, and Linux code reaches it through a bridge, so never import it directly in Linux-side code.
- Live mode must refuse to start on a non-demo account. Never place orders on traders' accounts: investor-password access is read-only.
- Only admins can start or stop live runs. Admin tools must never be exposed through the `agents` MCP access.
- **The product is multi-user from day one.** Each trader's accounts, rules and memory are isolated. "Founder-only first rollout" is a rollout step, not a design shortcut.
- `agents` never imports `backtester` code. Each project has its own dependencies, Dockerfile, compose file and deploy.
- Every stat the assistant shows must come from a backtest result. Never estimate or make up numbers.
- Report and live-view URLs are public to anyone with the link, so IDs must be long and unguessable. Reports are self-contained single HTML pages.
- Secrets live only in `deploy/targets/*.env` (git-ignored). Commit `*.env.example` with placeholders instead.
- "Clawd" in the founder's notes means OpenClaw.
- A stage is done only when it's deployed and running on the server, not just locally.

## Do not touch
- `docs/original_context/promt.txt`: the founder's original brief.
- `deploy/targets/*.env`: real secrets. Edit the `.env.example` files instead.
- `data/`, `runs/`, `reports/`: runtime output. `runs/<run_id>/` is a fixed record of a run; never rewrite it. Find runs through the SQLite database, not by scanning folders.

## Read when
- Starting or planning any task → `docs/dev/dev-plan.md`, to find the stage (B0–B5, A0–A4) and its status, then the project plan (`backtester-plan.md`, `agents-plan.md`) for its items and "Done when". Then follow the flow in `.claude/agents/README.md`.
- Working on `backtester` → `docs/business/backtester-spec.md` for requirements.
- Deciding product or user-facing behaviour → `docs/business/business-spec.md`; terms → `docs/business/glossary.md`.
- Making, changing or questioning a significant decision → `docs/decisions/`, per `docs/README.md` §5.
- A dev spec's review has no blocking findings → set the spec to `done`. A stage is deployed and running on the server → set its row in `docs/dev/dev-plan.md` §7 to `done` (`docs/README.md` §4).
- Writing a dev spec → copy `docs/dev/dev-spec-template.md` to `docs/dev/<stage-id>-<slug>.md` (e.g. `B1-data-cache.md`; a stage usually has several) and follow `docs/README.md` §7: at most 8 steps, all founder questions in one batch, stop after 2 review rounds that still block.
- Working inside a project → its `CLAUDE.md` and `README.md` (once they exist), and its `INSIGHTS.md`.
- Working on the server, repo tooling, or across both projects → root `INSIGHTS.md`.
- You confirmed something non-obvious, or are wrapping up a task → use the `engineering-insights` skill (`.claude/skills/engineering-insights/`) to add or update a short entry in the right `INSIGHTS.md` (the skill's "Route" step says which). When a stage is done, prune it with the same skill.
- Creating a project skeleton → add `<project>/CLAUDE.md` (stack, commands, conventions, gotchas; under 60 lines; include "Before starting → `INSIGHTS.md`") and `<project>/README.md` (what it is, API, env vars). Project-specific rules go there, not here.
