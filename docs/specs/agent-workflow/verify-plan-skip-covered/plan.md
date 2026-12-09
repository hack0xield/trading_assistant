# Plan: verify-plan.py skips pytest commands that check.sh already ran

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when done; the result lives in `.claude/hooks/verify-plan.py` and the docs in step 3.2.

- Branch: `tooling/verify-plan-skip-covered` · Workflow: single-agent, main session
- Status: implemented; 4.1, 4.2 pass (2026-12-09); 4.3 waits for the next feature's plan, then delete this plan

## 1. Problem

- **1.1** `verify-plan.py` runs `./check.sh`, whose `pytest -q` runs the whole suite except `mt5` tests. It then skips step Checks that are plain pytest, but runs every Verification command, and those are almost all plain pytest on files `check.sh` has just passed.
- **1.2** Measured on B1-strategy-sdk, 2026-12-09: `check.sh` 155 s (pytest 150 s), the two npm step Checks 39 s, 21 Verification commands 220 s. One run takes about 7 min. `test_run_backtest.py` runs 8 times per run and `test_bt_run.py` 5 times.
- **1.3** `verify-plan.py` runs 2–5 times per feature (implement Checks, each reviewer round, each fix round, Finish if code changed). That adds up to 8–20 min of reruns per feature.
- **1.4** The current step-Check rule (`PLAIN_PYTEST`) also skips `uv run pytest -m mt5 …`. `-m` replaces the default `-m "not mt5"`, so `check.sh` never ran those tests. The planner skill keeps MT5 out of step Checks today, so nothing is wrong yet.

## 2. Target behaviour

- **2.1** A command is **covered** when it parses (`shlex`) as `uv run [--frozen|--locked] pytest` followed only by `-q`, `-x`, `--tb=<style>`, `-k <expr>` and paths under `tests/` (with or without `::<name>`). Anything else (`-m`, `-o`, `-p`, `&&`, `cd`, another tool) is not covered and runs as today. Why an allowlist: a flag that changes the selection must never be treated as covered.
- **2.2** The same rule applies to step Checks and Verification commands. It replaces `PLAIN_PYTEST`, which closes 1.4.
- **2.3** Covered commands are skipped only if `check.sh`'s output has the line `ok   pytest`. Otherwise (ruff or lint-imports failed first, or pytest failed) every command runs as today.
- **2.4** A skipped command still proves it selects tests: the script runs it with `--collect-only` added after `pytest`. That takes about 1 s each. Exit 0 means it's covered. Any other exit (a missing file, a `-k` that matches nothing, an import error) prints `FAIL` with the output's tail. Why: without this, a Verification line that names a deleted or renamed test would report `ok`.
- **2.5** Output keeps one line per command and label. A covered command prints `ok     AC-10     <command> (ran in check.sh)`. The summary line becomes `verify-plan: N ok (C ran in check.sh), M failed, K manual`; `N` includes `C`.
- **2.6** Exit codes and the command order stay the same: `check.sh` first, then the rest in plan order, each unique command once.
- **2.7** Expected result on the 1.2 plan: about 155 s + 39 s + about 25 s of collection, so roughly 3.5 min instead of 7.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] The covered rule in `verify-plan.py`
- Files: `.claude/hooks/verify-plan.py` (change)
- Do: `covered(command) -> list[str] | None` returns the collect-only argv for a covered command (2.1), or `None`. `main` keeps the `check.sh` output and checks it for `^ok\s+pytest$` (2.3). For covered commands it runs the collect-only form and prints as 2.5; it runs the rest as today. Update the module docstring to say this. Drop `PLAIN_PYTEST`.
- Check: the sample plan in 4.1 gives the expected line for each command.

### 3.2 [x] Docs that describe what the script runs
- Files: `.claude/skills/implement/SKILL.md` (Checks), `.claude/agents/reviewer.md` (items 1 and 2), `.claude/agents/README.md` (row 5 and the Why item on `verify-plan.py`), `.claude/skills/implementation-planner/SKILL.md` (Verification lines: prefer the covered form for pytest, so they cost no rerun)
- Do: replace "each step Check that is not plain pytest and each Verification command" with the covered rule in one short clause, citing the script as the source. The reviewer takes `(ran in check.sh)` as evidence that the tests passed in the `check.sh` line. Extend the existing Why item with the 1.2 numbers (2026-12-09).
- Check: `grep -rnF "not plain pytest" .claude` finds nothing; `grep -F "ran in check.sh" .claude/agents/reviewer.md` finds a line.

## 4. Done when

- **4.1** A sample plan with `Project: backtester` in the scratchpad, run with `python3 .claude/hooks/verify-plan.py <folder>`, prints:
  - `ok … (ran in check.sh)` for `uv run pytest -q -x --tb=short tests/test_bt_run.py -k ac10`;
  - `FAIL` for `uv run pytest -q tests/test_missing.py` and for `uv run pytest -q tests/test_bt_run.py -k no_such_test`;
  - a real run (no suffix) for `uv run pytest -q -m mt5 tests/test_bt_run.py` and for `uv run pytest -q tests/test_steps.py && echo done`;
  - `manual` for a Verification line without a command, and the 2.5 summary line.
- **4.2** With a temporary `backtester/tmp_probe.py` containing `import os` (ruff F401), the same sample plan prints `FAIL check.sh` at ruff, and every covered command runs for real (no suffix). Delete the file afterwards.
- **4.3** After merge, on the B1-strategy-sdk plan (or the next feature's plan), one `verify-plan.py` run takes under 4 min and reports the same ok/failed result as before.
- **4.4** The worktree needs `npm ci` in `backtester/web` once before `check.sh` passes there.

## 5. Later

- **5.1** The pytest part of a step Check like `uv run pytest … && cd web && npm run check` still reruns; split such Checks or skip the parts `check.sh` covers.
- **5.2** *Dropped*: `pytest-xdist -n auto` in `check.sh`. Measured 165 s → 30 s on 12 cores, about 4.5 GB peak; the founder rejected it, since every core busy for 30 s slows the machine more than 165 s on one, and the run would depend on the core count. Fewer full-suite runs replaced it (`docs/README.md` 8.3, 2026-12-09).
