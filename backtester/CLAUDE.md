# backtester: agent map

MT5 access, strategy runner, HTML reports, REST API and MCP. Root `../CLAUDE.md` applies too.

Before starting → `INSIGHTS.md`.

## Stack
Python 3.12 · uv · ruff · pytest · import-linter. Versions are pinned in `pyproject.toml`. Web UI in `web/`: React + TypeScript on Vite, pinned in `web/package.json` (`react-spa` skill).

## Commands
- Install: `uv sync`
- Test: `uv run pytest` · tests that need the `mt5` container: `uv run pytest -m mt5` (needs `deploy/targets/local.env`; about 2 min; deletes and recreates the `backtester_mt5-terminal` volume)
- Never pass a bare `-m "not slow"`: it replaces `addopts`' `-m "not mt5"`, so the `mt5` tests run and recreate that volume. Write `-m "not slow and not mt5"` (or `"slow and not mt5"`), as `check.sh` does.
- Lint and format: `uv run ruff check --fix . && uv run ruff format . && uv run lint-imports`
- All checks, check-only: `./check.sh` (fast tier, 50 s) or `./check.sh --full` (adds `slow`, then a web build and the whole e2e suite, 500 s) (ruff, ruff format, import-linter, pytest, and `npm run check` in `web/` beside them, reported last; stops at the first failure; needs `npm ci` in `web/` once)

## Conventions
- **`backtester` follows Onion Architecture**: dependencies point inward to the core; ports only where two real implementations exist. Use the `onion-architecture` skill.
- Layers, outermost first: `entrypoints`, `adapters`, `app`, `domain` in `src/backtester/`. The import-linter contract fails on an outward import and on any module beside the four. Move the code, not the contract.
- Tests that need the MT5 terminal carry `@pytest.mark.mt5`; they are deselected by default.
- A change to a limit that `../assistant/instructions/facts/backtester.md` states (`JOB_WORKERS`, the queue limit, `RUN_MEMORY_MIB`, `JOB_TIMEOUT_S` in `server.env.example`, one instrument per run, run reuse, the redeploy rerun) updates that file, and `INSTRUCTIONS` in `entrypoints/mcp_server.py` where it states the limit, in the same change (`A1-backtests-in-chat` D-4). So does a new limit or a changed behaviour the assistant must know to plan jobs or explain results; what counts, the tests and the eval run: `../assistant/CLAUDE.md`, "Keep the model facts true" and "Behaviour evals".

## Data sources
- Need history (bars, ticks, trading sessions, CME margins, contract dates, instrument specs), missing data, or a new symbol or broker → `../docs/guides/data-sources.md`: the source of each data kind, the manual fetch steps, and how complete it is.
- Files fetched by hand live in `data/sources/` (git-ignored, local only); format samples in `tests/data/sources/`.

## Gotchas
- A test that copies the project to a temporary directory and runs a tool there sets `PYTHONPATH` to the copy's `src`. Otherwise the tool reads the installed original.
- Scratch files of a probe or profile (a run folder, a `big_run`) go in a `mktemp -d` under `/tmp`, removed when done; never in `/dev/shm`, which is RAM: `tests/conftest.py` sweeps only its own `pytest-bt-*`. Files a container wrote as root are removed with `docker run --user 0 … rm -rf`.
- The dev host's locale uses a decimal comma (`awk` prints `9,0`, `numfmt` `1,5M`, bash `time` `2m55,249s`). A script that parses or prints numbers sets `LC_ALL=C`, as `check.sh` and `status.sh` do.
