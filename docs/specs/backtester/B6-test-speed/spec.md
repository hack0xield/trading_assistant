# B6: Test speed: the fast tier back within its budget, a leaner slow tier

- Status: done
- Stage: — (no stage item and no roadmap row, founder 2026-12-18; `backtester/main-spec` 8.8 row 41) — Done when: the criteria hold on `main`; nothing to deploy.
- Supersedes: —
- Changed later: agent-workflow/sdd-plugin (2026-12-22, after this spec was done): AC-5, 8.2

## 1. Problem and motivation

- 1.1 The founder waits on agents that wait on `backtester/check.sh`. Its fast tier took 75.4 s against a 50 s budget (`test-time-budgets` D-2): pytest 75.2 s, with the web checks taking 24.9 s beside it (measured 2026-12-18 at `0ca6fa1`, 12 cores, warm caches). Run alone, the fast pytest stage takes 62.9 s for 3,362 tests, and 25 test phases go over 0.2 s, so `test-time-budgets` AC-9 no longer holds.
- 1.2 The API tests take about 40 s of the fast stage's 59 s of test time. Each one builds the app and a test client, about 60–100 ms per test (57 routes, and the MCP server is rebuilt every time). The largest files: `test_api_runs` 6.2 s, `test_api_lists` 6.1 s, `test_bt_live` 5.1 s, `test_api_spa` 4.5 s, `test_api_jobs` 4.5 s, `test_api_live_control` 4.3 s, `test_run_backtest` 3.3 s.
- 1.3 The slow pytest stage takes 346 s for 2,960 tests. 1,388 of them are always skipped: `test_proxy` crosses each mode with each path and skips the cases of the other mode. The largest files: `test_deploy_script` 50 s, `test_bt_run` 39 s, `test_new_type` 35 s (one test), `test_golden` 22 s, `test_ops_scripts` 21 s, `test_check_script` 21 s, `test_bt_rerun` 18 s, `test_atr_zone_replay` 15 s. With the web build and the e2e tests (71 s), the full tier takes about 495 s against its 500 s budget.
- 1.4 `test_api_chart.py::test_api_serves_any_range_of_a_5_year_run_within_300_mib_and_1_s` failed in the slow stage (3.1 s against its 1 s limit) and passes when run alone. A full-tier run can fail on the suite's own load.
- 1.5 The suite keeps growing because there is no rule against a test that checks again what another test already checks, or that checks nothing the product code could break. Examples: constants pinned with no requirement behind them, and parametrized cases of one input class.

## 2. Goals

- 2.1 The fast tier back within its 50 s budget.
- 2.2 The full tier within 400 s, and passing on every run.
- 2.3 Fewer tests that cost time and catch nothing: duplicates and tests of nothing the product code could break are removed in the files that hold the time, in both tiers (D-6).
- 2.4 Each test in the right tier: a slow test in the fast tier is marked `slow`; a test marked `slow` that does nothing slow moves to the fast tier.
- 2.5 No loss of coverage: every acceptance criterion cited before is still cited, and the golden results and contract files stay as they are.
- 2.6 The rules written where agents write tests, so that the suite stays lean.

## 3. Non-goals

- 3.1 Web unit tests (vitest) and the Playwright e2e suite. Vitest and the other web checks run beside pytest in 25 s and slow it by about 11 s (measured 2026-12-18); e2e takes 71 s. Either can be a later refinement (founder, 2026-12-18).
- 3.2 Running tests in parallel (`pytest-xdist`). The founder rejected it (`implement-session-review` plan 5.1; `test-time-budgets` 3.2, D-1).
- 3.3 New budgets in `check.sh`. They stay at 50 s and 500 s; the 400 s full-tier target of this spec is its own (D-2).
- 3.4 Tests marked `mt5`. They run only against the MT5 container, outside both tiers.
- 3.5 Any change to product behaviour, golden results or the API and MCP contracts (D-4).
- 3.6 A new check script or marker. `ac-citations.py`, `check.sh` and the `slow` marker are enough.
- 3.7 A roadmap item. This spec is listed only in `backtester/main-spec` 8.8 (founder, 2026-12-18; D-1).
- 3.8 Removing tests from test files outside the swept files. They follow the AC-18 rules when a later spec touches them (founder, 2026-12-18; D-6).

## 4. User stories

- 4.1 As the founder, I wait about 30 s less each time an implementer runs the fast gate, so that a spec's implementation runs take minutes less.
- 4.2 As an implementer agent, I read one rule for when a test is worth adding, so that I don't add a test that checks what another test already checks.

## 5. Acceptance criteria

Time (local 12-core machine, warm caches, nothing else running):

- **AC-1** WHEN `./check.sh` runs after the change, `check.sh` shall report a fast-tier time within its 50 s budget. (covers 2.1)
- **AC-2** WHEN `./check.sh --full` runs after the change, `check.sh` shall report a full-tier time of at most 400 s. (covers 2.2)
- **AC-3** WHEN `./check.sh --full` runs twice in a row after the change, both runs shall pass. (covers 2.2, 1.4)
- **AC-4** WHEN the fast pytest stage runs alone after the change, `test-time-budgets` AC-9 shall hold: no test phase takes over 0.2 s. (covers 2.4)

Coverage kept:

- **AC-5** WHEN `python3 .claude/hooks/ac-citations.py backtester/tests --base <base>` runs after the change, it shall report no missing citation and exit 0. (covers 2.5) *Changed after this spec was done, by agent-workflow/sdd-plugin 7.2, 2026-12-22: the script is now the `sdd` plugin's `sdd-ac-citations` command, same arguments.*
- **AC-6** WHEN the suite passes after the change, `git diff <base> -- backtester/tests/golden backtester/contract backtester/web/openapi.json` shall be empty. (covers 2.5)
- **AC-7** The suite shall keep at least one `slow` end-to-end test for each entrypoint and ops script that has one on the base commit (`bt` subcommands, REST API, MCP, `mt5ctl`, `deploy.sh`, `check.sh` and the other scripts), as `test-time-budgets` AC-14 defines. (covers 2.5)
- **AC-8** IF the change edits product code, THEN every API, MCP and CLI response shall stay as on the base commit, and the edit shall only make building or starting the app cheaper. (covers 2.1, 3.5)

Removed tests (rules of D-3):

- **AC-9** WHEN a test is removed as a duplicate, a kept test at the same or a lower level shall assert the same observable result for the same kind of input. (covers 2.3)
- **AC-10** WHERE an entrypoint test (CLI, API, MCP, script) in a swept file (D-6) and a lower-level test assert the same result, the entrypoint test shall keep only what the entrypoint itself decides: arguments, exit code, HTTP status, output or response format. (covers 2.3)
- **AC-11** WHERE parametrized cases in a swept file (D-6) belong to one input class, that file shall keep one case for that class plus one case for each boundary the class's criterion names. (covers 2.3)
- **AC-12** The swept files (D-6) shall have no test whose assertions hold whatever the product code does: one that checks only a test helper or fake, library or framework behaviour, or a value the test itself set. (covers 2.3)
- **AC-13** The swept files (D-6) shall have no test case that skips itself in every environment where its tier runs, such as a case of one proxy mode run under the other mode in `test_proxy.py`. (covers 2.3, 1.3)
- **AC-14** IF a test in a swept file (D-6) only asserts a constant's value, THEN it shall stay only when a spec or the founder sets that value and no behaviour test fails when the value changes. (covers 2.3)

Tiers:

- **AC-15** WHEN a test marked `slow` starts no process or server, opens no socket, waits on no real timeout and has no phase over 0.2 s, the suite shall run it in the fast tier, unmarked. (covers 2.4)
- **AC-16** WHERE several tests share one fixture instance (module or session scope), each of them shall only read it, and WHEN any one of them runs alone (`pytest <file>::<test>`), it shall pass. (covers 2.1, 2.5)

Record and rules:

- **AC-17** WHEN the change goes to review, the plan's Open findings shall list each removed test and each test moved between tiers, with the rule that removed or moved it (AC-9–AC-15) and, for a duplicate, the test that covers it instead. (covers 2.3, 2.5)
- **AC-18** The `onion-architecture` skill's Testing section shall state, in one line each, that a test which asserts what another kept test at the same or a lower level asserts is not added (AC-9–AC-11), and that a test whose assertions hold whatever the product code does is not added (AC-12–AC-14). (covers 2.6)

## 6. Edge cases

- 6.1 A duplicate pair where both tests cite criteria of different specs → keep one and add the other's citation to it, so that AC-5 still holds.
- 6.2 A constant pinned by the founder and used by no behaviour test (for example `GAP_THRESHOLD`, 3 h) → its test stays (AC-14).
- 6.3 A slow test that is the only end-to-end test of an entrypoint → stays `slow` and is not removed (AC-7), but may shrink its inputs.
- 6.4 A test marked `slow` that runs under 0.2 s only because the earlier tests of its file warmed a cache → it stays `slow` unless it also runs under 0.2 s alone.
- 6.5 A timing bound in a test (for example the chart test's 1 s) fails under the full tier's own load → the test measures so that the load of other tests can't fail it, or the run that measures is isolated from it; the bound itself, set by a spec, doesn't change (AC-3).
- 6.6 A shared app fixture whose test writes a run, a job or a config → that test gets its own fixture (AC-16).
- 6.7 The fast tier meets 50 s only with the web checks idle → AC-1 is measured as `check.sh` runs it, with the web checks beside pytest.
- 6.8 A test needs docker and docker is missing → it skips, as today; that is not a case that skips in every environment (AC-13).

## 7. Non-functional requirements

- 7.1 Performance: fast tier within `check.sh`'s 50 s budget, full tier at most 400 s (AC-1, AC-2), on the machine and caches of `test-time-budgets` 7.1.
- 7.2 Reliability: the full tier passes on two consecutive runs (AC-3).

## 8. Inputs (provenance)

- 8.1 Tier times and per-file test times — [deterministic: `check.sh` output and pytest `--durations`/`--junitxml` at `0ca6fa1`, 2026-12-18]
- 8.2 Acceptance-criterion citations before and after — [reused: `.claude/hooks/ac-citations.py`, `test-time-budgets` AC-12] *Changed after this spec was done, by agent-workflow/sdd-plugin 7.2, 2026-12-22: the script is now the `sdd` plugin's `sdd-ac-citations` command, same arguments.*
- 8.3 Tier rules, `slow` marker and budgets — [reused: `test-time-budgets` AC-1–AC-14, D-1–D-4; `onion-architecture` Testing]
- 8.4 Golden results and contract files — [reused: `backtester/tests/golden`, `backtester/contract/*.json`, `backtester/web/openapi.json`]

## 9. Untrusted inputs

_None: the change reads only repo files and the output of its own test runs._

## 10. Decisions

- **D-1** This work has no stage item or roadmap row. It is block 41 in `backtester/main-spec` 8.8, and its `Stage:` line is `—` (founder, 2026-12-18). Why: it refines the test suite, not a product feature. Rejected: a new B6 roadmap item — the founder declined it.
- **D-2** The fast tier only has to stay within `check.sh`'s 50 s budget; the 35 s fast-tier target is dropped (founder, 2026-12-18). The full tier has a target of 400 s, kept in this spec. The `check.sh` budgets stay at 50 s and 500 s (founder, 2026-12-18). Why: the full tier sat at its budget; measured after the sweep, `check.sh fast` took 45.8 s and the fast pytest stage alone 34.7 s, while `npm run check` beside pytest adds about 11 s, which this spec doesn't touch (3.1). Rejected: lowering the `check.sh` budgets — a busy machine would warn more often, while the targets apply only to this change; cutting about 11 s more from pytest, or measuring pytest alone against 35 s — the founder kept the result as it stands.
- **D-3** A test is removed when a kept test at the same or a lower level asserts the same observable result for the same kind of input (a duplicate), or when its assertions hold whatever the product code does. A constant's test stays only when a spec or the founder sets the value and nothing else would catch a change. Coverage is guarded by the AC citations (AC-5), not by a new tool. Why: the founder asked for both removals (2026-12-18), and the AC citations already proved a rewrite safe in `test-time-budgets`. Rejected: mutation testing to prove which tests are useless — a new dependency and minutes per run for the same answer; removing only slow tests — the fast tier's cost is mostly the number of API tests, not any single test (1.2).
- **D-4** Tests may share read-only fixtures (for example one app per test module), set up more cheaply and shrink their inputs. Product code may change only to make building or starting the app cheaper, with no change to any response or contract (AC-6, AC-8). Why: building the app and a test client costs 60–100 ms per test, over about 40 s of the fast stage (1.2). Rejected: sharing fixtures that tests write — they would depend on test order (`test-time-budgets` D-1); a mock app in API tests — it would stop testing the real routes.
- **D-5** No test parallelism, as `test-time-budgets` D-1 and `implement-session-review` decided (founder, 2026-12-18). Why: it keeps every core busy and makes times depend on the core count. Rejected: `pytest-xdist` with a few workers — the same objection on a smaller scale.
- **D-6** The removal sweep of AC-10–AC-14 covers only the swept files: each file under `backtester/tests/` whose tests sum to over 1 s in the fast pytest stage or over 10 s in the slow pytest stage, measured as 8.1 does at the base commit, plus `test_proxy.py` (AC-13's example). Test files outside that set follow the AC-18 rules when later specs touch them (founder, 2026-12-18). Why: a claim over the whole suite (171 test files, about 55k lines) can be proved by no command, and the implementer and the reviewer would each have to read the whole suite; the swept files hold about 60 % of the test time. Rejected: a whole-suite sweep — about 3 more plan steps and roughly 4–6 M tokens, for files that cost little time.

## 11. Open questions

_None._
