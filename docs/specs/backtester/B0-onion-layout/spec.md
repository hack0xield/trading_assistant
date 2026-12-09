# B0: Onion layout and layer contract

- Status: done
- Stage: `B0.8` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Supersedes: —

## 1. Problem and motivation

- 1.1 The founder and every later session add code to `backtester`. Without a check, MT5, file and HTTP code leaks into the core, and the core can no longer be tested without MT5 or reused across backtest, live and signal modes (ARCH-4.1, ARCH-4.4).

## 2. Goals

- 2.1 The `backtester` Python project with the four layer packages of ARCH-4.1, empty.
- 2.2 A layer break fails lint, both alone and inside the project's one check-only command.

## 3. Non-goals

- 3.1 `B0.7` — Dockerfile, compose, `deploy.sh` and the health endpoint get their own spec.
- 3.2 The stage's "Done when" — needs the server; checked at the stage end.
- 3.3 Ports, use cases or a CLI in the layers (B1.13 onwards). The `bt` console script (B1.31).
- 3.4 Contracts for third-party imports (`domain` and `app` without I/O libraries, no `MetaTrader5` on the Linux side), once such dependencies exist.
- 3.5 `check.sh` for `agents`, with its skeleton.

## 4. User stories

_None._

## 5. Acceptance criteria

- **AC-1** The `backtester/src/backtester/` package shall hold exactly the packages `domain`, `app`, `adapters`, `entrypoints`. (covers `B0.8`)
- **AC-2** The `lint-imports` layer contract shall fail every outward import between layers and any module beside the four layers, and pass every inward import. (covers `B0.8`)
- **AC-3** IF a ruff-clean change breaks the layer contract, THEN `./check.sh` shall exit 1 with `FAIL lint-imports`. (covers `B0.8`)
- **AC-4** The project as built shall pass all four checks of `./check.sh`. (covers `B0.8`)

## 6. Edge cases

- 6.1 A new package beside the layers (e.g. `backtester/utils`) → lint fails and names it.
- 6.2 A check fails → `./check.sh` stops there, prints its output and `FAIL <name>`, and runs no later check.

## 7. Non-functional requirements

- 7.1 `./check.sh` is check-only and needs no MT5. Tests that need the terminal carry the `mt5` marker and run only on the server.

## 8. Inputs (provenance)

- 8.1 The repo's own files: the layer packages and the import contract in `pyproject.toml` — [deterministic: repo files]

## 9. Untrusted inputs

_None: the feature reads only the repo's own files._

## 10. Decisions

- **D-1** The `layers` contract is exhaustive: any module or package directly under `backtester` that is not a layer fails lint. Why: code beside the layers would escape the contract. Rejected: a non-exhaustive contract — new top-level packages go unchecked.
- **D-2** `pytest` deselects `mt5` tests by default (`-m "not mt5"`); the server runs `uv run pytest -m mt5`. Why: there is one terminal (ARCH-3.1), and local checks must not need it.
- **D-3** `./check.sh` runs ruff check, ruff format check, `lint-imports` and pytest in that order, stops at the first failure and prints one line per check. *Replaced by test-time-budgets D-1, 2026-12-09.*

## 11. Open questions

_None._
