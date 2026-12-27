# Trading Assistant v2: agent map

A multi-user AI assistant for prop-firm traders, offering pattern alerts, market context, discipline coaching and backtests. It is built as standalone Python projects: `backtester` comes first, then `assistant`, our own agent loop on the Claude API with a web chat app.

## Stack
Python 3.12 · uv · ruff · pytest · pydantic · FastAPI · MCP · SQLite · Docker Compose · MetaTrader 5 (under Wine) · Claude API · React.
Pin versions in each project's `pyproject.toml`, not here.

## Where things live
- `backtester/`: MT5 access, strategy runner (historical backtests and live demo), web UI (the main interface), REST API and MCP.
- `backtester/strategies/<type>/<name>.json`: strategy configs. Each strategy type is one Python class with a pydantic schema.
- `assistant/`: the assistant: agent loop, login, web chat app. It reaches `backtester` only through the API/MCP.
- `proxy/`: the one public HTTPS entry on a target (Caddy on 80 and 443) for `backtester`'s `PUBLIC_HOST` and the chat's `CHAT_HOST`; its own deploy and target file (`A0-skeleton` D-1).
- `<project>/deploy/targets/<target>.env`: per-target deploy settings and secrets (git-ignored).
- `docs/`: the architectural spec. `product.md` (BIZ) and `product-backtester.md` (BTS): what the product does and for whom. `architecture.md` (ARCH): module boundaries, contracts, data flow, stack, deploy, invariants. `glossary.md`. `roadmap.md` (order, stage status) and `roadmap-backtester.md`, `roadmap-assistant.md` (stage items, "Done when"). `guides/`: how-to guides. Conventions: the `sdd` plugin's `docs/conventions.md` (`conventions <n.n>`), and this repo's overlay `.claude/sdd-overlay.md` (`overlay <n.n>`: contract, input cost, interview checks, EARS examples). `docs/README.md`: the docs index, layout and ID prefixes.
- `docs/specs/<project>/`: one folder per project (`backtester`, `assistant`). `main-spec.md` says how the project is built and lists its building blocks; `<stage-id>-<slug>/` holds one feature per folder. `spec.md` (what and why, permanent) and `plan.md` (how, temporary). Templates come from the `sdd` plugin.
- `docs/original_context/promt.txt`: the founder's original brief, in Russian.
- `docs/strategies/<type>/`: the founder's strategy descriptions, one folder per strategy type; `source/` holds the originals.
- The flow per feature spec is the `sdd` plugin (`sdd@claude-sdd`, enabled in `.claude/settings.json`; who does what: its `docs/flow.md`): skills `/sdd:spec-creator`, `/sdd:implementation-planner`, `/sdd:implement`, `/sdd:engineering-insights`, `/sdd:session-review`; agents `sdd:implementer`, the read-only `sdd:reviewer` (spec alignment) and `sdd:code-reviewer` (code), `sdd:spec-editor`; `/sdd:commit-main`, which the founder alone starts; commands `sdd-check-spec`, `sdd-verify-plan`, `sdd-lint`, `sdd-test` on the Bash PATH. Its settings: `.claude/sdd.json`. The **owner** in the plugin's docs is the founder. Plugin changes are made in its own repo, `../claude-sdd-marketplace`, and tried here with `claude --plugin-dir ../claude-sdd-marketplace/plugins/sdd`.
- `.claude/skills/`: project skills and when each applies (`README.md`).

## Commands
There is no root workspace, so `cd backtester`, `cd assistant` or `cd proxy` first.
- Install: `uv sync` · test: `uv run pytest` · lint and format: `uv run ruff check --fix . && uv run ruff format .`, plus `uv run lint-imports` in `backtester` and `assistant`
- Check: `./check.sh` is the fast gate, `./check.sh --full` the full tier; run single tests while iterating
- Deploy and ops: `./deploy.sh <target>` · `./status.sh <target>` · `./logs.sh <target>` · `./stop.sh <target>` (`<target>` is `local` or `server`)
- Backtest: `uv run bt run strategies/<type>/<name>.json --from YYYY-MM-DD --to YYYY-MM-DD`
- If a script doesn't exist yet, build it as `docs/architecture.md` §6 describes. Don't invent another workflow.

## Rules
- **Never commit, merge or push until the founder asks in the current message.** The main session creates feature branches itself; other git writes wait for the founder too. Subagents run read-only git only (`status`, `diff`, `log`, `show`, `blame`, `branch --show-current`), plus the `git stash -q && <test>; git stash pop -q` command of the `sdd:implementer` agent's Rule 8. The plugin's git guard hook asks for approval before git writes. Exception: the `sdd:spec-editor` subagent commits a spec change the founder approved in the calling session.
- **Each feature gets its own git branch**, which the main session creates when work starts (a spec's `plan.md` names it in `Branch:`), unless the user says otherwise.
- Write docs, specs, code and comments in English, even when the user writes in Russian.
- Docs are short numbered items (3.1, 3.2…) grouped by topic, with no intros or version tables. Mark Claude's proposals **[P]**.
- `docs/architecture.md` holds only what shapes the whole: boundaries, contracts, data flow, stack, invariants. A feature detail goes there only if it changes one of these.
- A feature spec covers the problem and its user, goals and non-goals, user stories when they help, acceptance criteria `AC-n` in EARS, edge cases, the non-functional requirements that apply, inputs with their provenance, untrusted inputs, decisions `D-n`, and open questions as `[NEEDS CLARIFICATION]`. Implementation details, file lists and order of work go in `plan.md` unless part of the contract (conventions 7.12, overlay 9.2); criteria state observable results, not mechanisms. A few pages is a guide; if it keeps growing, it mixes features or the plan.
- `plan.md` is temporary: written before implementation, deleted when the spec is `done`. Nothing durable goes there. Decisions go in the spec's Decisions, and also in `architecture.md` when they change the overall structure. There are no ADRs.
- Write each requirement once; elsewhere cite its ID (`BIZ-3.1`, `BTS-1.18`, `ARCH-3.1`, `B1.27`, `B0-onion-layout D-1`). Never renumber items; mark removed ones *Dropped*. Details: conventions §2.
- Requirement docs (the product docs, glossary, `architecture.md`, roadmaps, `spec.md` files) change only when the founder asks, with one exception: whoever makes a change that makes an item of a `done` spec untrue adds the conventions 5.4 note to it, without asking. `spec-creator` writes the spec (through the `sdd:spec-editor` agent for a change approved during planning or implementing), `implementation-planner` the plan; `implement` writes the spec's status, the plan's markers and Open findings, the `architecture.md` changes the spec decided, the result docs (guides, project READMEs) and `INSIGHTS.md`, then deletes the plan. Subagents write nothing, except `spec-editor` (a founder-approved spec change) and the step subagents `implement` starts (chunks and `multi-agent` waves), which write only their steps' files, and in chunks and fix rounds those 5.4 notes (conventions 5.4, 8.9, 8.11). Details: conventions 3.4–3.6.

## Gotchas
- **There is only one MT5 terminal on the server.** It is logged in to one demo account and is also the source of historical data. Never design per-user or per-account terminals. Watching traders' own accounts needs a separate source, such as a cloud MT5 API.
- Read history from the local Parquet cache and fetch only what's missing. Don't overload the single MT5 instance.
- The official `MetaTrader5` package is Windows-only. It runs inside Wine, and Linux code reaches it through a bridge, so never import it directly in Linux-side code.
- Live mode must refuse to start on a non-demo account. Never place orders on traders' accounts: investor-password access is read-only.
- No login for now in `backtester`: anyone using its web UI can do everything. `assistant` has a minimal login (`A0-runtime` D-3). Starting or stopping live runs is never exposed through the `assistant` MCP access.
- **Single user first, multi-user by design** (ARCH-7.1). Only the founder uses the product for now. Multi-user needs shape only overall architecture; don't build login, roles or per-user limits yet. One exception: each trader's monthly spending budget in `assistant` (`A1-runtime-limits` D-1).
- `assistant` never imports `backtester` code. Each project has its own dependencies, Dockerfile, compose file and deploy.
- Every stat the assistant shows must come from a backtest result. Never estimate or make up numbers.
- The web UI and MCP go through the same REST API (ARCH-4.7). Every run opens from a UI link with its run ID in the path; the assistant sends that link.
- Secrets live only in `deploy/targets/*.env` (git-ignored). Commit `*.env.example` with placeholders instead.
- "Clawd" in the founder's older notes means OpenClaw, dropped on 2026-12-24 (`A0-runtime` D-2).
- No OpenRouter or other gateway for traders' requests in production: Anthropic only, so a misuse restriction hits one trader's user profile, not our whole account (`A0-runtime` D-5). The eval judge, which reads only made-up test chats, may use OpenRouter (`A1-evals` D-2).
- A stage is done only when it's deployed and running on the server, not just locally.

## Do not touch
- `docs/original_context/promt.txt`: the founder's original brief.
- `docs/strategies/*/source/`: the founder's original strategy files.
- `deploy/targets/*.env`: real secrets. Edit the `.env.example` files instead.
- Runtime output (price cache, run results): don't edit it by hand.

## Read when
- Starting or planning any task → `docs/roadmap.md`, to find the stage (B0–B6, A0–A4) and its status, then `roadmap-backtester.md` or `roadmap-assistant.md` for its items and "Done when". Then follow the `sdd` flow (its `docs/flow.md`).
- Working on `backtester` → `docs/product-backtester.md` for requirements; any code → `docs/architecture.md`.
- Deciding product or user-facing behaviour → `docs/product.md`; terms → `docs/glossary.md`.
- Making, changing or questioning a significant decision → the spec's Decisions and `docs/architecture.md`, per conventions §5.
- A stage is deployed and running on the server (not just locally) → the founder runs `./deploy.sh server`; the main session checks the stage's "Done when" there (`./status.sh server` and the checks it names), then sets its row in `docs/roadmap.md` §7 to `done`.
- Specifying a stage item → the `spec-creator` skill, which interviews the founder and writes `docs/specs/<project>/<stage-id>-<slug>/spec.md` (e.g. `docs/specs/backtester/B1-data-cache/`; a stage usually has several) by conventions §7. Planning a spec, after the founder says plan it → `implementation-planner`, which reviews the requirements, asks about parallel steps only when they are worth it, and writes its `plan.md` by §8. Implementing a spec → the `implement` skill, in a new session.
- Working inside a project → its `CLAUDE.md` and `INSIGHTS.md` only. Its `README.md` when you need its layout, commands, env vars or ops; the behaviour of a feature is in its spec.
- Working on the server, repo tooling, or across both projects → root `INSIGHTS.md` only. Never another folder's file; a spec across both projects reads both (`engineering-insights` skill, Read).
- You confirmed something non-obvious, or are wrapping up a task → use the `engineering-insights` skill (`sdd` plugin) to add or update a short entry in the right `INSIGHTS.md` (the skill's "Route" step says which). When a stage is done, prune it with the same skill.
- Creating a project skeleton → add `<project>/CLAUDE.md` (stack, commands, conventions, gotchas; under 60 lines; include "Before starting → `INSIGHTS.md`") and `<project>/README.md` (what it is, API, env vars). Project-specific rules go there, not here.
