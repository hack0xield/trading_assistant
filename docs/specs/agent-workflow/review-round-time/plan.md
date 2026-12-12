# Plan: shorter review rounds: reuse a verify-plan run, run it in the background, a smaller full tier

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when 4.3 is measured. The result lives in the script, agent, skills and docs named in the steps.

- Branch: `tooling/review-round-time` · Workflow: single-agent, main session
- Status: approved by the founder (2026-12-12), points 1–4 (2.1–2.5)

## 1. Problem

- **1.1** Review round 1 runs `verify-plan.py` twice on the same tree: the implement session runs it in Checks, then the reviewer runs it again (`reviewer.md` Method 2). On B2-run-viewer: main 18:29–18:36, reviewer 18:36–18:44 (`review-b2-run-viewer/report.md` 5). Since `21651d7` the repeat is only in round 1; in fix rounds the reviewer's run is the round's only full check.
- **1.2** The reviewer starts `verify-plan.py` within a minute and waits for it, then reads. Its round time is about the run's time: 7.9, 8.5, 7.7 and 9.5 min against runs of 7.1–7.3 min; round 5, told not to run it, took 1.7 min (`report.md` 5.2). The reading and the run don't depend on each other.
- **1.3** Every review round pays one `./check.sh --full`: 312–341 s on B2-run-viewer, 362 s on B2-run-panels, budget raised to 500 s (`test-time-budgets` D-2). It grows with each spec, and the slow stage is most of it.
- **1.4** Measured 2026-12-12 on the B6-crowded-markers worktree, `uv run --frozen pytest -q -m "slow and not mt5" --durations=30`: 668 tests, 403 s. The 30 slowest phases take 243 s:
  - `tests/test_check_script.py`: 166.7 s, nine tests at 16.5–21.5 s each plus `[web]` at 3.8 s. Each runs a project copy's whole `check.sh`, including `npm run check` in `web/` (biome, `tsc`, vitest, `check:api`), though only `test_stops_at_the_first_failed_check[web]` and `test_web_check_needs_node_modules` are about the web stage;
  - `tests/test_new_type.py::test_a_new_type_passes_the_checks_in_a_copy`: 23.5 s;
  - `tests/test_golden.py` 13.1 s, `tests/test_bt_run.py` 12.5 s, the rest under 7 s per file.
- **1.5** At Finish, `implement` reruns the whole `verify-plan.py` when code or tests changed since the last run (Finish 2). After a review round with no blocking findings, the main session's non-blocking fixes (Review 6) often change only tests, and the rerun costs about 7 min for them (B6-crowded-markers, 2026-12-12). The full tier passed on the tree before those changes.
- **1.6** Removing the run from the reviewer when `implement` starts it is rejected: fix rounds would then end with no full-tier run, so slow tests and the `WARN unmarked slow` rule (`reviewer.md` Method 3) would go unchecked until the merge.

## 2. Target behaviour

- **2.1 Reuse.** `verify-plan.py` keeps its last passing result and reuses it when nothing it checks has changed:
  - Fingerprint: SHA-256 over `git rev-parse HEAD`, then the path and content of every file `git ls-files -c -o --exclude-standard` lists (tracked, plus untracked not ignored; deleted files as absent), except the plan file, plus the ordered list of commands `collect()` returns. Why: the plan's markers and Open findings change between runs and don't change what runs; its commands do.
  - Store: one file, `$(git rev-parse --git-path verify-plan-last.json)`: the fingerprint, the finish time, each file's path and hash, and the run's output. Inside the git dir, so per worktree and never tracked. Only a run that exits 0 is stored; a failure always reruns.
  - On a match it runs nothing, prints `verify-plan: same tree as the passing run of <time>, output reused (fingerprint <first 12>)` and then the stored output, and exits 0.
  - `--fresh` runs and stores anyway.
  - `--changed` runs nothing and prints the paths whose hash differs from the stored run (added, edited or deleted), one per line, for 2.5; exit 2 when nothing is stored.
  - Not detected: `node_modules`, `.venv`, the uv cache, MT5 or Docker state. Accepted: they don't change between round 1's two runs; `--fresh` covers a doubt.
- **2.2** The reused output is evidence for the reviewer: the script, not a caller's claim, checked the tree. Its rule "claims are not evidence; output of commands you ran yourself is" stays as written.
- **2.3 Background in the reviewer.** The reviewer starts `verify-plan.py` in the background first, does Method 1, 3, 4 and 5, then reads the run's output for Method 2, waiting for it only then. It stops the job before it reports if the job is still running (`implementer.md` 5). The wait uses the mechanism step 3.2 proves works inside a subagent; never `pgrep -f` (root `INSIGHTS.md`, 2026-12-09).
- **2.4 Smaller full tier.** The slowest `slow` tests are cut by the rules that exist: move a check down a level (`test-time-budgets` D-4), drop a test only when another test cites the same criterion. Parallelism, shared module-scoped servers and changed-tests-only stay rejected (`test-time-budgets` D-1). Target in 4.2.
  - `test_check_script.py`: the `project` fixture gets a stub `web/` (a `package.json` whose `check` script only echoes) for every test that isn't about the web stage; the two web tests keep the real copy. What each test asserts about ordering, tiers, budgets and warnings stays the same, since the web stage's content isn't what they check. Every `check.sh` run already runs the real web check.
  - `test_new_type.py` runs no web stage: it runs ruff, `lint-imports` and four test files in a copy, `test_golden.py` among them. It is the next candidate only if 4.2 isn't met without it.
- **2.5 Finish after test-only changes** (`implement` Finish 2). `python3 .claude/hooks/verify-plan.py --changed <folder>` lists the files changed since the last passing run (2.1), the reviewer's last round included:
  - only tests changed (`backtester/tests/`, `*.test.ts(x)`, `web/e2e/`): run `./check.sh` and `uv run pytest -q <changed test files>` (pytest selects `slow` tests too, only `mt5` is off by default), plus `npm run test -- <file>` for changed web tests;
  - `src/`, `web/src` (non-test), config, `pyproject.toml`, `uv.lock` or `package.json` changed: `verify-plan.py` in full, as today;
  - only docs changed: nothing more; Finish 4's `check-spec.py` is enough, as today;
  - nothing stored (exit 2): `verify-plan.py` in full.
  Why: a test-file change can break only its own tests and the lint, while a small code change can break an end-to-end test in a file nobody touched.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] Reuse in `verify-plan.py`
- Do: add `fingerprint(plan_path, commands) -> str`, the store read and write, `--fresh` and `--changed` (2.1). Update the module docstring ("writes nothing" becomes "writes only its last passing result, in the git dir"). Tests in `.claude/tests/test_verify_plan.py`, in a temporary git repo: same tree reuses; an edit to a tracked file, a new untracked file, a deleted file or a changed command reruns; a marker-only edit to the plan reuses; a failing run is not stored; `--fresh` reruns; `--changed` lists an edited, a new and a deleted file and nothing else, and exits 2 with no store.
- Files: `.claude/hooks/verify-plan.py`, `.claude/tests/test_verify_plan.py`
- Check: `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests/test_verify_plan.py`

### 3.2 [x] Probe: waiting on a background job inside a subagent
- Do: start a `general-purpose` subagent that runs `sleep 90; echo done` with `run_in_background`, reads two files, then waits for the job. Try in order: (a) the harness's completion notice reaching the subagent before it ends its turn; (b) a foreground `timeout 600 bash -c 'until grep -q "^exit " <log>; do sleep 5; done'` on a log the job ends with `echo "exit $?"`. Record which works, and whether the 180 s harness limit applies, with `engineering-insights` in the root `INSIGHTS.md`.
- Files: `INSIGHTS.md`
- Check: `grep -F "subagent" INSIGHTS.md` finds the entry.

### 3.3 [x] Cut the slow stage
- Do: apply 2.4 to `test_check_script.py`. Then rerun the 1.4 measurement on `main`; if the slow stage is still over 4.2, take the next files from its list the same way and note what moved where. Every criterion that cited a removed test still cites one (`.claude/tests/test_ac_citations.py`).
- Files: `backtester/tests/test_check_script.py`, and the files the rerun names
- Check: `cd backtester && ./check.sh --full`

### 3.4 [x] Reviewer, implement and docs
- Do:
  - `reviewer.md`: Method 2 and Limits 1 follow 2.2 and 2.3; Method order says start the run first, read its output last.
  - `.claude/agents/README.md`: rows 5 and 37 (the script now writes into the git dir, nothing tracked), and a dated Why line for 2.1–2.3.
  - `session-review`: `session_metrics.py` counts a `verify-plan.py` call that printed `output reused` apart from a real run, so suite calls stay comparable with older rows.
- Files: `.claude/agents/reviewer.md`, `.claude/agents/README.md`, `.claude/skills/session-review/session_metrics.py`, `.claude/tests/test_session_metrics.py`
- Check: `grep -F "output reused" .claude/agents/reviewer.md .claude/skills/session-review/session_metrics.py` finds both; `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests`

### 3.5 [x] Finish after test-only changes
- Do: in the `implement` skill, Finish 2 follows 2.5; the final report names which check Finish ran. In `.claude/agents/README.md`, a dated Why line.
- Files: `.claude/skills/implement/SKILL.md`, `.claude/agents/README.md`
- Check: `grep -F "changed test files" .claude/skills/implement/SKILL.md` finds the rule.

## 4. Done when

- **4.1** Every step's Check passes and the `.claude/tests` suite passes. On a spec folder with a plan, two `verify-plan.py` runs in a row: the second prints `output reused` and takes under 5 s; after a one-line edit to a test file, it runs in full.
- **4.2** After 3.3, on `main` with warm caches: `test_check_script.py` takes under 40 s in total, the slow stage under 250 s (403 s in 1.4), and `./check.sh --full` under 300 s, the budget before D-2 raised it.
- **4.3** On the next spec implemented after the merge, measured by `session-review`:
  - the reviewer's round-1 `verify-plan.py` call reused the main session's run;
  - each review round's wall time is at most the `verify-plan.py` run plus 2 min, not run plus reading;
  - no reviewer left a background job running after its report.
  - if only tests changed after the last review round, Finish ran `./check.sh` and the changed test files, not `verify-plan.py`.

## 5. Later

- **5.1** The main session could start `verify-plan.py` in the background right after a fix round and call the reviewer at once, the reviewer joining the running job instead of starting its own. Needs a lock in the script; only worth it if 4.3 shows rounds still waiting on the run.

## 6. Open findings

- [x] R1.1 spec: 2.5 treats all of `backtester/tests/` as test files, but it holds shared helpers (`conftest.py`, `fakes.py`, `golden.py`, `e2e_app.py`, `api_server.py`, `fake_mt5.py`, `strategies.py`, `data/`, `golden/`); a changed helper would get `./check.sh` (fast only) and a pytest run that collects nothing — plan 2.5, `.claude/skills/implement/SKILL.md` Finish 2 (founder 2026-12-12: only `tests/**/test_*.py` and `web/src/**/*.test.ts(x)` are test files; helpers, data and `web/e2e/` get the full run)
- [x] R1.2 spec: 2.5 counts `web/e2e/` as tests run by `npm run test -- <file>`, but vitest includes only `src/**/*.test.{ts,tsx}`; Playwright specs run only via `npm run e2e` — plan 2.5, `.claude/skills/implement/SKILL.md` Finish 2 (founder 2026-12-12, as R1.1)
- [x] R1.3 correctness: a failing run left an earlier stored pass, so the next plain run reused it — `.claude/hooks/verify-plan.py` main
- [x] R1.4 correctness: background verify-plan runs were matched to any later reused line, so a twice-read log or a quoted report moved a real run — `.claude/skills/session-review/session_metrics.py` measure
- [x] R1.5 correctness: `verify-plan.py --changed` counted as a verify-plan run — `.claude/skills/session-review/session_metrics.py` CATEGORIES
- [x] R1.6 test gap: no test for not storing a tree changed during the run, the run outside git, `--changed` outside git, or `--changed` listing a deleted tracked file — `.claude/tests/test_verify_plan.py`
