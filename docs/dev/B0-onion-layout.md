# B0: Onion layout and layer contract

- Status: done
- Stage: `B0.8` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Project: backtester · Branch: `feature/b0-onion-layout`

## 1. Scope

- 1.1 In: the `backtester` Python project without deploy, the four layer packages, the import-linter `layers` contract, `check.sh`, the project `CLAUDE.md` and `README.md`.
- 1.2 Out: `B0.7` — Dockerfile, compose, `deploy.sh` and the health endpoint get their own spec; this one takes only the project files B0.8 needs.
- 1.3 Out: the stage's "Done when" — needs the server; checked at the stage end.

## 2. Constraints

- 2.1 Layers, outermost first: `entrypoints`, `adapters`, `app`, `domain`. A module may import only from its own layer and layers further in. — `ADR-0003` | skill `onion-architecture`
- 2.2 Python 3.12, uv, ruff, pytest; versions pinned in `pyproject.toml`. — `DEV-2.1` | root `CLAUDE.md` Stack
- 2.3 **[P]** Dependencies: none at runtime; dev group exactly `pytest==9.2.0`, `ruff==0.17.6`, `import-linter==2.17`. Build backend `uv_build>=0.9.7,<0.10`.
- 2.4 **[P]** Ruff: `line-length = 100`, `lint.select = ["E", "F", "I", "B", "UP"]`.
- 2.5 **[P]** pytest marker `mt5` (needs the MT5 terminal, server only), deselected by default with `addopts = ["--strict-markers", "-m", "not mt5"]`; the server runs `uv run pytest -m mt5`.
- 2.6 **[P]** The contract is `exhaustive`: a module or package directly under `backtester` that is not one of the four layers also fails lint.
- 2.7 `check.sh` is check-only and needs no MT5; stops at the first failure; prints one line per check, plus the output of a failed check. — `agent-workflow-plan.md` 3.2.3
- 2.8 Tests that copy the project to a temporary directory and run a tool there set `PYTHONPATH` to the copy's `src`. Without it the tool reads the installed original, and a planted violation passes.
- 2.9 Layers stay empty packages: no ports, use cases or CLI. — `B0.8` | `B1.13` onwards fills them

## 3. Steps

### 3.1 [x] Create the project and the four layer packages
- Files: `backtester/pyproject.toml` (new), `backtester/uv.lock` (new), `backtester/src/backtester/__init__.py` (new), `backtester/src/backtester/{domain,app,adapters,entrypoints}/__init__.py` (new), `backtester/tests/test_layers.py` (new), `backtester/src/backtester/.gitkeep` and `backtester/tests/.gitkeep` (remove, with `rm`)
- Skills: `modern-python`, `uv`, `ruff`, `onion-architecture`, `python-testing-patterns`
- Do: name `backtester`, version `0.1.0`, `requires-python = "==3.12.*"`, no `authors`; build backend, dev group, ruff and pytest settings per 2.3–2.5. `test_layers.py`: `pkgutil.iter_modules(backtester.__path__)` gives exactly the four names from 2.1, all packages.
- Check: `uv sync --locked && uv run pytest tests/test_layers.py && uv run ruff check . && uv run ruff format --check .`

### 3.2 [x] Add the `layers` contract
- Files: `backtester/pyproject.toml` (change), `backtester/tests/test_layer_contract.py` (new)
- Skills: `onion-architecture`, `python-testing-patterns`
- Do: `[tool.importlinter]` `root_package = "backtester"`; one contract of type `layers` with `containers = ["backtester"]`, the layers of 2.1 and `exhaustive = true`. Tests copy `pyproject.toml` and `src` to `tmp_path` (2.8), plant one module and run `lint-imports --no-cache` there: each of the 6 outward imports exits non-zero and the output names the two layers; each of the 6 inward imports exits 0; a package `backtester/utils` exits non-zero and is named; the unchanged copy exits 0.
- Check: `uv run lint-imports --no-cache && uv run pytest tests/test_layer_contract.py`

### 3.3 [x] Add `check.sh`
- Files: `backtester/check.sh` (new, executable), `backtester/tests/test_check_script.py` (new)
- Skills: `uv`, `ruff`, `python-testing-patterns`
- Do: runs from its own directory, in this order: `ruff-check` (`ruff check .`), `ruff-format` (`ruff format --check .`), `lint-imports` (`lint-imports --no-cache`), `pytest` (`pytest -q`), each through `uv run --locked`. Prints `ok   <name>`, or the output and `FAIL <name>`, then exits 1. Tests copy `pyproject.toml`, `uv.lock`, `src` and `check.sh` (no `tests/`, so no recursion) and run the copy with `UV_PROJECT_ENVIRONMENT` set to the current venv, `UV_NO_SYNC=1` and 2.8. One planted problem per check: exit 1, last line `FAIL <name>`, earlier checks `ok`, no later check named. The planted `domain` → `app` import is otherwise ruff-clean.
- Check: `uv run pytest tests/test_check_script.py && ./check.sh`

### 3.4 [x] Add the project docs and move the onion rule
- Files: `backtester/CLAUDE.md` (new), `backtester/README.md` (new), `CLAUDE.md` (change)
- Skills: `onion-architecture`
- Do: `backtester/CLAUDE.md`, under 60 lines: stack, commands (install, test, lint with `uv run lint-imports`, `./check.sh`), conventions, gotchas, "Before starting → `INSIGHTS.md`", and the onion rule moved from the root file's Rules. `README.md`: what it is; API and env vars "none yet". Root `CLAUDE.md`: remove the onion rule; add `uv run lint-imports` for `backtester` to the lint command. Change nothing else there.
- Check: `test "$(wc -l < CLAUDE.md)" -lt 60 && grep -qF 'INSIGHTS.md' CLAUDE.md && grep -qF 'onion-architecture' CLAUDE.md && grep -qF 'lint-imports' ../CLAUDE.md && ! grep -qF 'Onion Architecture' ../CLAUDE.md && test -s README.md`

## 4. Acceptance criteria

- 4.1 `backtester/src/backtester/` holds exactly the packages `domain`, `app`, `adapters`, `entrypoints` (covers `B0.8`) — `uv run pytest tests/test_layers.py`
- 4.2 Every outward import between layers, and any module beside the four layers, fails `lint-imports`; every inward import passes (covers `B0.8`) — `uv run pytest tests/test_layer_contract.py`
- 4.3 The contract runs alongside ruff: a ruff-clean layer violation makes `check.sh` exit 1 with `FAIL lint-imports` (covers `B0.8`) — `uv run pytest tests/test_check_script.py`
- 4.4 The project as built passes all four checks (covers `B0.8`) — `./check.sh` exits 0 and prints four `ok` lines

## 5. Open questions

_None._

## 6. Later

- 6.1 Contracts for third-party imports (`domain` and `app` without I/O libraries, no `MetaTrader5` on the Linux side), once such dependencies exist.
- 6.2 `bt` console script (B1.31).
- 6.3 `check.sh` for `agents`, with its skeleton.

## 7. Open findings

_None._
