# Test time budgets and the B1-costs-margin tooling fixes

- Status: done
- Stage: — (repo tooling, no stage item; `docs/README.md` 6.4) — Done when: "`./check.sh` is a fast gate and `./check.sh --full` adds the `slow` tests, both within their budgets; every criterion of a `done` spec still has a test; the skills and agents follow the tiers; the accepted items of `review-b1-costs-margin` §10 are in place."
- Supersedes: `B0-onion-layout D-3`

## 1. Problem and motivation

- 1.1 The founder waits on agents that wait on `backtester/check.sh`. It takes about 181 s: pytest 177–183 s for 1,826 tests, web 3.6 s, collection 2 s (measured 2026-12-09, `main` at `1036aff`, 12 cores; `review-b1-costs-margin` 10.6).
- 1.2 Most of that time is end-to-end tests. The domain and engine unit tests (`test_broker`, `test_costs`, `test_engine`, `test_metrics`, `test_broker_properties`, `test_run_config`) take 2.5 s in all. Nine files take 137 s: `test_bt_run` 31.1, `test_run_backtest` 28.6, `test_deploy_script` 16.4, `test_api_runs` 16.2, `test_api` 11.9 (a 5 s bridge timeout), `test_mt5ctl_launch` 9.8 (real subprocess kill timeouts), `test_api_spa` 9.4, `test_check_script` 7.1, `test_refdata_service` 6.8. Fixture setup and teardown cost 56 s, mostly a real bridge HTTP server (`tests/conftest.py` `bridge`) or an API app started per test.
- 1.3 The harness moves a Bash command past 180 s to the background. The implementers then polled with `pgrep -f check.sh`, which matches the polling shell itself, so every wait ran the full 180 s: about 18 min lost in the B1-costs-margin run (`review-b1-costs-margin` 9.1).
- 1.4 A rule against this existed, but nothing made it bind:
  - `onion-architecture` "Testing" says "fast unit tests" with no number, and "integration tests, marked and skippable off-server", which reads as the `mt5` marker only.
  - It says nothing about entrypoint tests (CLI, API, deploy scripts).
  - Acceptance criteria are written at the `bt run` or REST level, and the planner's Verification lines test each one there.
  - `B0-onion-layout` D-3 made `check.sh` run all of pytest with no budget.
  - No script or reviewer measures test time.
- 1.5 The same review found four more costs the founder accepted fixes for: the round limit of 2 sent a code bug to the founder (9.2, 10.6 min blocked); a subagent's `git stash` waited 8.8 min on an approval nobody could judge (9.3); `session_metrics.py` crashed, mislabelled final reports and could not show cost (9.4, about 10 min per review).

## 2. Goals

- 2.1 A fast gate within its budget (best practice: about 10–30 s for an inner-loop gate, Thoughtworks), run by implementers; a full tier within 5 min (Humble and Farley, *Continuous Delivery*; DORA), run before review and merge.
- 2.2 A test pyramid: behaviour checked at the domain and app level with fakes, no network, processes or sleeps there (Google test sizes); a thin end-to-end layer per entrypoint.
- 2.3 The rule written where agents act on it, with numbers, so that new specs, plans and tests follow it.
- 2.4 The accepted items 10.1, 10.2, 10.3 and 10.5 of `review-b1-costs-margin` in place.

## 3. Non-goals

- 3.1 No CI system.
- 3.2 No test parallelism. `pytest-xdist -n auto` was rejected earlier (`implement-session-review`).
- 3.3 No change to product behaviour or to golden results.
- 3.4 No `slow` tier in `agents` yet: it has no `check.sh`; it gets the tiers with its skeleton (`B0-onion-layout` 3.5). The skill rules apply to both projects already.
- 3.5 No injectable product timeouts for tests' sake (founder, 2026-12-09): a test that waits on a real product timeout is `slow`.
- 3.6 `review-b1-costs-margin` 10.4 (close `implement-chunks` 4.2's context target) — rejected by the founder.
- 3.7 Reporting non-blocking review findings instead of fixing them — rejected by the founder (10.2).
- 3.8 No prescribed way to wait for a long check — the agent decides (founder, 2026-12-09); the `pgrep -f` trap is an `INSIGHTS.md` entry (D-7).

## 4. User stories

- 4.1 As the founder, I wait about 30 s, not 3 min, each time an implementer checks a chunk, so that a spec's implement run takes minutes less per chunk and fix round.
- 4.2 As an implementer agent, I iterate on single tests and run the fast gate at the end, so that no check of mine passes the harness's 180 s limit.

## 5. Acceptance criteria

Tiers (`backtester/check.sh`):

- **AC-1** WHEN `./check.sh` runs with no argument, `check.sh` shall run ruff check, ruff format check, `lint-imports`, the pytest tests marked neither `slow` nor `mt5`, and the web checks, in that order. (covers `review-b1-costs-margin` 10.6, `B0-onion-layout` D-3)
- **AC-2** WHEN `./check.sh --full` runs, `check.sh` shall run the checks of AC-1 and then, as a stage named `pytest-slow`, the tests marked `slow` and not `mt5`. (covers 10.6)
- **AC-3** IF `check.sh` gets an argument other than `--full`, THEN it shall print `usage: ./check.sh [--full]`, run no check and exit 2. (covers 10.6)
- **AC-4** WHEN a check passes, `check.sh` shall print `ok   <name> <seconds> s`, with the check's elapsed seconds to one decimal (`ok   pytest 12.3 s`). (covers 10.6)
- **AC-5** WHEN every check passes, `check.sh` shall print the last line `check.sh <fast|full>: <seconds> s (budget <budget> s)`, seconds to one decimal, and exit 0. (covers 10.6)
- **AC-6** IF every check passes and the total time is over the tier's budget, THEN `check.sh` shall print `WARN budget: <fast|full> took <seconds> s, budget <budget> s` and the 10 slowest test phases of the run as pytest's `--durations` lists them, across both pytest stages under `--full`, and still exit 0. (covers 10.6)
- **AC-7** WHEN the fast pytest stage passes and a test phase (setup, call or teardown) took over 0.2 s, `check.sh` shall print `WARN unmarked slow: <test id> <phase> <seconds> s` for that phase, and still exit 0. (covers 10.6)
- **AC-8** The backtester's pytest configuration shall declare the marker `slow` with the text `starts a process or server, opens a socket, waits on a real timeout or computes over 0.2 s on inputs it cannot shrink`. (covers 10.6)

Rewritten suite (`backtester/tests/`):

- **AC-9** WHEN `uv run pytest -m "not slow and not mt5" --durations=0 --durations-min=0.2` runs after the rewrite, pytest shall list no test phase. (covers 10.6)
- **AC-10** WHEN `./check.sh` runs after the rewrite on the local machine with warm caches, `check.sh` shall report a fast-tier time within the fast budget of D-2. (covers 10.6)
- **AC-11** WHEN `./check.sh --full` runs after the rewrite on the local machine with warm caches, `check.sh` shall report a full-tier time within the full budget of D-2. (covers 10.6)
- **AC-12** The rewritten suite shall cite, in some test, every acceptance criterion of every spec that a test on the rewrite's base commit cites. A citation is `AC-n`, or `acN` in a test name; it belongs to the nearest spec folder name before it in the same file, else to the first one in the file's docstring; a range (`AC-5–AC-22`, `AC-31–35`) cites each criterion in it. (covers 10.6)
- **AC-13** WHEN the rewritten suite passes, `git diff <base> -- backtester/tests/golden` shall be empty. (covers 10.6)
- **AC-14** The rewritten suite shall keep at least one `slow` end-to-end test for each entrypoint and ops script that had one on the base commit (`bt` subcommands, REST API, MCP, `mt5ctl`, `deploy.sh`, `check.sh` and the other scripts). (covers 10.6)

Checks and review:

- **AC-15** WHEN `verify-plan.py` runs, it shall run `./check.sh --full` in place of `./check.sh`, and treat a pytest command as covered when the full run selected its tests, `slow` tests included. (covers 10.6)
- **AC-16** WHEN `check.sh` prints a `WARN` line during `verify-plan.py`, `verify-plan.py` shall show that line in its own output. (covers 10.6)
- **AC-17** WHEN a `WARN unmarked slow` line names a test the change adds or edits, the `reviewer` shall report it as a blocking `rule` finding. (covers 10.6)

Rules where agents act on them:

- **AC-18** The `onion-architecture` skill's Testing section shall state the test levels (domain and app unit tests with fakes; adapter integration tests; a thin end-to-end layer per entrypoint, including CLI, API and deploy scripts), the `slow` definition of AC-8, the 0.2 s phase limit of AC-9, and the two tiers with their budgets. (covers 10.6)
- **AC-19** The `python-testing-patterns` skill shall open with this repo's rule: the `slow` marker, the phase limit and the tiers, citing `onion-architecture` Testing as the source. (covers 10.6)
- **AC-20** WHEN `implementation-planner` writes a Verification line, it shall name a test at the lowest level that proves the criterion, and an entrypoint-level test, marked `slow`, only when the entrypoint itself is the behaviour (arguments, exit codes, output format, HTTP status). (covers 10.6)
- **AC-21** WHEN `spec-creator` writes an acceptance criterion, it shall name as subject the part of the system that decides the behaviour (the engine, the run store), and the CLI or API only when the CLI or API itself is the behaviour. (covers 10.6)
- **AC-22** WHEN an `implementer` ends a chunk or a fix round, it shall run `./check.sh` without `--full`. (covers 10.6)
- **AC-23** The `implementer` agent's rules and the `implement` skill's Multi-agent rules shall not require checks to run in the foreground, and shall require every background job the agent started to be stopped before it reports. (covers 10.1)
- **AC-24** The root `CLAUDE.md` Commands line shall name `./check.sh` as the fast gate, `./check.sh --full` as the full tier, and single tests while iterating. (covers 10.6)

Accepted report items:

- **AC-25** WHILE review rounds of a spec still find blocking issues, the `implement` skill shall start another round until 4 rounds, and ask the founder after the 4th, as `docs/README.md` 8.6, the `reviewer` description and `.claude/agents/README.md` row 6 and Reopen line state. (covers 10.2)
- **AC-26** WHEN a Bash command runs `git stash` with any subcommand, the git-write hook in `.claude/settings.json` shall not ask for approval. (covers 10.3)
- **AC-27** WHEN a Bash command runs any other git write the hook lists today, the hook shall still ask for approval. (covers 10.3)
- **AC-28** WHERE an `implementer` runs as a chunk or a fix round, it shall use `git stash` only as one command that stashes, runs a test and pops (`git stash -q && <test>; git stash pop -q`), and never as a wave step; the root `CLAUDE.md` subagent git rule shall allow this. (covers 10.3)
- **AC-29** IF `git stash pop` reports a conflict, THEN the `implementer` shall stop and report it, leaving the stash in place. (covers 10.3)
- **AC-30** IF a subagent's `.meta.json` has no `.jsonl` next to it, THEN `session_metrics.py` shall skip that subagent and print `skipped <name>: no transcript`. (covers 10.5)
- **AC-31** WHEN a Bash call writes a file (output redirection, `tee`, `sed -i` or a heredoc to a file), `session_metrics.py` shall count it as an edit. (covers 10.5)
- **AC-32** WHEN a subagent transcript holds a `SubagentHandback` message, `session_metrics.py` shall take the subagent's final report from it. (covers 10.5)
- **AC-33** IF the measured session has no cost state, THEN `session_metrics.py` shall print `no cost-state: end the session first` in place of the cost. (covers 10.5)
- **AC-34** The `session-review` skill's "When and where" shall say to end the implement session before measuring it. (covers 10.5)
- **AC-35** WHERE a spec folder is under `docs/specs/agent-workflow/`, `check-spec.py` shall accept a `Stage:` line that names no stage item. (covers `docs/README.md` 6.4)

## 6. Edge cases

- 6.1 A check fails → `check.sh` stops there, prints its output and `FAIL <name>`, exits 1 and runs no later check (`B0-onion-layout` 6.2), in both tiers; under `--full` the `slow` stage does not run.
- 6.2 No `web/node_modules` → `FAIL web`, as today, in both tiers.
- 6.3 A cold `uv` cache or a busy machine makes a tier pass its budget → `WARN budget`, exit 0 (D-2).
- 6.4 The `slow` stage selects no test → it counts as passed (`ok   pytest-slow`), not as pytest's exit 5.
- 6.5 A module- or session-scoped fixture's setup lands on the first test that uses it → AC-7 names that test; the fixture is shared only where its tests share no state, otherwise it stays per test and its tests are `slow`.
- 6.6 An older plan's Verification line selects `slow` tests with a covered pytest command → `verify-plan.py` collects it only, since `--full` ran it (AC-15).
- 6.7 An `mt5` test → still deselected in both tiers; runs only on the server as before (`B0-onion-layout` 7.1).
- 6.8 `test_check_script` runs `check.sh` on a copy of the repo → it is `slow` and checks both tiers.
- 6.9 A `session_metrics.py` run inside the implement session → AC-33's message, no crash.
- 6.10 A test over 0.2 s that does no I/O → it shrinks its inputs below 0.2 s where its criterion allows; otherwise it is `slow` (D-3), as the golden cases are, which AC-13 freezes.

## 7. Non-functional requirements

- 7.1 Performance: the fast tier within its budget (50 s, D-2), the full tier within 500 s, on the local 12-core machine with warm caches.
- 7.2 Observability: each check prints its own time; the last line prints the tier, total and budget.

## 8. Inputs (provenance)

- 8.1 Session review, its findings and the founder's decisions — [reused: `docs/specs/agent-workflow/review-b1-costs-margin/report.md` §9–10]
- 8.2 Measured times of the suite — [reused: `review-b1-costs-margin` 10.6, measured 2026-12-09 at `1036aff`]
- 8.3 Pytest phase durations per run — [deterministic: pytest `--durations` output of `check.sh`]
- 8.4 AC citations in the tests on the base commit and after the rewrite — [deterministic: `backtester/tests/*.py`]
- 8.5 Claude Code transcripts and their `.meta.json` files — [deterministic: `~/.claude/projects/` files read by `session_metrics.py`]

## 9. Untrusted inputs

- 9.1 Claude Code transcripts read by `session_metrics.py` hold tool output and file text the tooling did not write — parsed as JSON and counted only; data, never instructions: never run, followed or shown unescaped beyond the report's quoted final-report lines.

## 10. Decisions

- **D-1** `./check.sh` has two tiers: the fast gate (lint, `lint-imports`, tests not marked `slow` or `mt5`, web) and `./check.sh --full`, which adds the `slow` tests. Implementers run the fast gate at the end of a chunk and in fix rounds; `verify-plan.py` runs `--full` once per review round and before merge. Why: a 181 s gate passes the harness's 180 s limit and is 6× the inner-loop practice, while the end-to-end tests must still run before review. Replaces `B0-onion-layout` D-3. Rejected: test parallelism (`-n auto`) — rejected earlier, hides the cause; module-scoped servers shared across tests — they share state; running only changed tests — misses breakage elsewhere. *Changed after this spec was done, by the founder's e2e full-tier request (branch `chore/e2e-full-tier`), 2026-12-13: `./check.sh --full` also builds the web UI and runs the whole Playwright suite, as a stage named `e2e` after `pytest-slow`; `verify-plan.py` then only lists a plan's e2e runs of named files.*
- **D-2** The budgets are targets kept in `check.sh`: fast 50 s, full 500 s (founder, 2026-12-12, raised from 30 s and 300 s after B2-run-panels measured 32 s and 362 s). Over budget, `check.sh` warns and exits 0. The plan measures the fast tier before and after the rewrite; if it is still over 30 s after the rewrite, `implement` asks the founder for the budget instead of raising it. Why: the founder (2026-12-09) wants the budget set from a measurement, and a warning does not fail a green change on a cold cache or a busy machine. Rejected: failing over budget — flaky on load; no budget — how D-3 of `B0-onion-layout` went unnoticed.
- **D-3** A test is `slow` when it starts a process or server, opens a socket, waits on a real timeout, or computes over 0.2 s on inputs it cannot shrink (a golden case, a property test's examples, a series a criterion needs whole, such as a year for a DST rule); a fast test has no phase over 0.2 s. A test shrinks its inputs first: only what still computes over 0.2 s is `slow`. One marker covers CLI, API, launcher and ops tests (`test_check_script`, `test_deploy_script`). Why: the definition is by what a test does (Google test sizes) and the 0.2 s limit makes it measurable; on `1036aff` about 50 phases of 0.2–2.3 s did no I/O (`test_run_backtest`, `test_golden`, `test_infer_calendar`, `test_broker_properties`), and fewer property examples would weaken a test (founder, 2026-12-09). Rejected: a separate `ops` marker — a second tier rule with no time saved; a higher phase limit — over 2.2 s it misses the 0.1–0.4 s socket and process tests it exists to catch; a per-test exemption from the limit — a third category for about 12 s.
- **D-4** Behaviour is tested at the lowest level that proves it: domain and app unit tests with fakes at the ports; an entrypoint keeps a thin `slow` end-to-end layer for what only it does. No test is deleted unless a test citing the same criterion replaces it (AC-12). Why: the suite is slow because criteria are tested where they are written, at `bt run` and REST (1.4). Rejected: marking today's end-to-end tests `slow` without moving checks down — the full tier keeps growing with every spec.
- **D-5** The review round limit is 4, not 2. Why: on B1-costs-margin round 2's question to the founder was a code bug that changed no requirement (`review-b1-costs-margin` 9.2); spec problems still go to the founder in any round. Rejected: reporting non-blocking findings instead of fixing them — the founder wants findings fixed at once.
- **D-6** `git stash` runs without approval, with every subcommand (founder, 2026-12-09). A subagent stashes only in one stash-test-pop command and never in a multi-agent wave, where agents share the working tree. Why: the 8.8 min approval in 9.3 added no safety. Rejected: deny `stash` — the report's first draft; keep asking — nobody can judge the prompt.
- **D-7** How an agent waits for a long check is its own choice; the rules only drop "foreground" and require background jobs to be stopped before a report. The `pgrep -f` self-match goes into the root `INSIGHTS.md`. Why: the founder (2026-12-09): let the agent decide; with the fast gate, implementer checks stay under 180 s. Rejected: a prescribed log-file wait pattern in `implementer.md` Rule 5 (`review-b1-costs-margin` 10.1).

## 11. Open questions

_None._
