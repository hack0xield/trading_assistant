# assistant: agent map

The AI assistant for traders: agent loop, login and web chat app. Root `../CLAUDE.md` applies too.

Its design: `../docs/specs/assistant/main-spec.md`.

## Stack
Python 3.12 · uv · ruff · pytest · import-linter · FastAPI · SQLite · Docker Compose. Chat app in `web/`: React + TypeScript on Vite, Biome, Vitest. Versions are pinned in `pyproject.toml` and `web/package.json`.

## Commands
- Install: `uv sync` · `npm ci` in `web/`
- Test: `uv run pytest` · tests that need a Docker daemon: `uv run pytest -m docker` · the paid smoke test (spends money, needs `ANTHROPIC_API_KEY` in the shell): `uv run pytest -m paid`
- Never pass a bare `-m "not slow"`: it replaces `addopts`' `-m "not docker and not paid"`. Write `-m "not slow and not docker and not paid"`.
- Lint and format: `uv run ruff check --fix . && uv run ruff format . && uv run lint-imports`
- All checks, check-only: `./check.sh` (fast tier, 30 s) or `./check.sh --full` (adds `slow` and the Playwright browser tests, `npm run build && npm run e2e` in `web/`)
- Chat app (`web/`): `npm run dev` (proxies `/api` to port 8000) · `npm run check` · `npm run build` · `npm run design:screens` (the design pictures)
- Deploy and ops: `./deploy.sh`, `./status.sh`, `./logs.sh`, `./stop.sh`, `./backup.sh`, `./restore.sh`, `./asst.sh` with target `local` or `server`

## Conventions
- **Onion Architecture**: `entrypoints`, `adapters`, `app`, `domain` in `src/assistant/`, dependencies pointing inward, ports only where two real implementations exist. Skill `onion-architecture`, module map `assistant/main-spec` 4.1.2.
- The import-linter contract fails on an outward import and on any module beside the four. Move the code, not the contract.
- **Chat app look**: `web/DESIGN.md` is the approved design, pictures in `web/design/screens/`; skills `ui-design`, `shadcn`, `react-spa`.
- **Model facts**: `instructions/facts/*.md` hold what the model must know of the systems behind its tools (`backtester.md`: `backtester`'s limits, `account-source.md`: Myfxbook's, `discipline.md`: our own rule checks), one line per fact naming its source; every request puts them after `instructions/assistant.md`, in name order (`A1-backtests-in-chat` D-4).
- **Keep the model facts true**: a change to logic, limits or data the model tells traders about or plans by (here, in `backtester` or in an outside source) updates, in the same change, every line it makes untrue in `instructions/facts/*.md`, `instructions/assistant.md` and the tool descriptions, and the tests that pin them (`tests/test_facts.py`; a new file also `tests/test_eval_report.py`). Add a fact only when the model would answer or plan wrongly without it and no tool result tells it: every request pays for each line. A plan names these files in the step that changes the logic.
- **Behaviour evals** (`A1-evals` AC-28): the plan of a spec that changes the assistant instructions, the model facts, the tools offered to the model or the default model ends with a step that deploys `local` and runs `./asst.sh local eval` once, which must exit 0; a run that exits 2 counts as not run. The run goes in the step's `Do:`, not its `Check`, which `sdd-verify-plan` runs again each review round.
- **Test trader with a real account** (`local` only): trader `mfxcheck`, chat at `http://localhost:8100`, password in `~/.config/trading-assistant/mfxcheck.password` (outside the repo; if lost, `./asst.sh local trader set-password mfxcheck`). Linked to Myfxbook account 12383649: Admirals demo 42909200, hedging, zone `Europe/Athens`, symbols with a `-T` suffix. Use it to test accounts, discipline rules and reviews on real data; its reviews spend money. Its overtrading threshold is 3, not the default 10. Trades go through the founder's MT5 terminal (Wine prefix `~/.mt5`), only when the founder allows it in that session, and only after checking the login is 42909200 and a demo. `account remove` deletes its stored history: ask first. Its Morning brief, Market dates and News warnings are `Off` in Settings, as on every test account, so they spend nothing; turn them on only to test them, then back off (`A3-reminders` D-6).
- Tests that need a real Docker daemon carry `@pytest.mark.docker`; slow ones `@pytest.mark.slow`, ones that call a paid provider `@pytest.mark.paid`.

## Gotchas
- Never import `backtester` code. Reach it only through its REST API and MCP (ARCH-1.6).
- On the `trading` network the service is `assistant`, port 8000; never `api` or `worker`.
- `deploy/targets/*.env` holds real secrets: never read or edit it; edit the `.env.example` files.
- Every stat shown to a trader comes from a backtest result. Never estimate or make up numbers.

Before starting → `INSIGHTS.md`
