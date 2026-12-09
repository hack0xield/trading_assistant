# B1-execution implement session: time, tokens, issues and fixes

Session of 2026-12-09, 05:08–07:30 Kyiv (03:08–05:30 UTC). Transcript: `~/.claude/projects/-home-epershyn-Documents-trading-assistant-v2/b93a9255-272b-46fd-a331-e89d1dab8600.jsonl`, subagents in `b93a9255-…/subagents/`.

**Short answer:** about 65 of the 142 minutes went to waiting for the test suite to run, and almost all of that came from the same suite being re-run over and over. Chunks cut tokens a lot. The skip-covered change for `verify-plan` works, but it doesn't touch the part that's actually slow.

## Time

| Phase | Minutes |
|---|---|
| Subagent coding (chunks 1–5) | 44 |
| Waiting on `check.sh` inside chunks | 22 |
| `verify-plan` (8 × `check.sh`) | 22 |
| Main session re-running each chunk's Check | 15 |
| Reviewer (6 min its own `verify-plan`) | 13 |
| Blocked: spec conflict → founder | 12 |
| Step 2.8 redo (incl. `check.sh`) | 10 |
| Start + Finish + commit | 4 |

- **`./check.sh` ran about 28 times**, and the whole suite is serial: 1,706 tests in 165 s on a 12-core machine.
  - The subagents ran it 13 times.
  - The main session ran it 5 more times, re-running each chunk's Check.
  - `verify-plan` ran it 8 times.
  - The reviewer started it again; that run was killed after 6 minutes.
- **The slowest test files** are `test_bt_run` (28 s), `test_run_backtest` (25 s), `test_deploy_script` (16 s) and `test_api_runs` (15 s).

## Tokens

| Session | Turns | Cache read | Cache write | Output |
|---|---|---|---|---|
| Main session | 87 | 10.0 M | 0.16 M | 53 k |
| Chunk 1 (2.1) | 23 | 1.6 M | 0.10 M | 16 k |
| Chunk 2 (2.2–2.3) | 32 | 4.0 M | 0.15 M | 85 k |
| **Chunk 3 (2.4–2.5)** | **86** | **16.9 M** | 0.26 M | 91 k |
| Chunk 4 (2.6–2.7) | 38 | 3.1 M | 0.10 M | 30 k |
| Chunk 5 (2.8, blocked) | 28 | 2.7 M | 0.12 M | 31 k |
| Chunk 5 redo | 44 | 3.3 M | 0.32 M | 21 k |
| Reviewer (Sonnet) | 21 | 1.9 M | 0.13 M | 24 k |
| **Total** | 363 | **44.2 M** | 1.35 M | 358 k |

Chunk 3 alone was 38 % of all cache reads. It covered two large steps touching 22 files, and its context averaged about 200 k tokens per turn.

## Did the two workflow changes help?

**Implement chunks: yes, for tokens.** This spec has 61 criteria; the earlier ones had 46–54.

| Session | Criteria | Total cache read | Main session cache read | Cache read per criterion |
|---|---|---|---|---|
| B1-strategy-sdk | 46 | 56.4 M | 49.1 M | 1.23 M |
| B1-reference-data | 54 | 59.4 M | 58.2 M | 1.10 M |
| **B1-execution** | 61 | **44.2 M** | **10.7 M** | **0.72 M** |

The main session's context stayed small, which cut its cache reads by about 80 %. The trade-off is that every subagent starts cold and re-reads the spec, plan and rules, so cache writes rose 20–60 %. Output tokens stayed about the same, since that is the actual work.

**`verify-plan` skip-covered: it works, but it barely matters.** On the AC-46…AC-50 question:
- **Each command runs once:** the script groups lines by command text, so the 59 Verification lines became 13 distinct commands, each run once.
- **Covered commands only collect:** all 13 were already covered by `check.sh`, so they ran with `--collect-only`, about 2 s each.
- **The real cost is the step Checks:** 7 distinct step Checks end in `&& ./check.sh`. The script can only shorten a bare pytest command, so each of those ran the full suite: 7 × 2.75 min plus the first `check.sh`, about 22 minutes.

**Who ran `verify-plan`:** the main session ran it once and the reviewer once; the reviewer's own instructions (`.claude/agents/reviewer.md` step 2) tell it to. No implementing subagent ran `verify-plan`, but each one ran `check.sh` through its step Checks.

## Issues
1. **The test suite ran about 28 times** (above). The causes:
   - Every step Check ends in `&& ./check.sh`.
   - The implement skill makes the main session re-run each Check after the subagent already did.
   - `verify-plan` re-runs the suite for every distinct step Check.
   - The reviewer re-runs `verify-plan`.
2. **Background work left running.** Several subagents started `check.sh` with Monitor or in the background, then reported before it finished:
   - The step 2.8 redo agent did its work in 10 minutes but stayed alive for 38. Its leftover `check.sh` ran at the same time as the main session's `verify-plan`, so both were slower.
   - The chunk 2 agent used TaskStop 3 times.
   - Nothing in the subagent prompt rules forbids this.
3. **The plan's `Files` missed affected files.** Two chunks finished with `check.sh` failing because files outside their list broke:
   - `test_metrics.py` and `e2e_app.py` broke when `simulated.py` was removed.
   - Four test files broke from the new param defaults.
   - Each failure cost a report, a fix in the main session and a re-run.
4. **The spec conflict surfaced last.** The property tests (step 2.8) found the AC-55 conflict only after everything else was built. That cost 12 minutes of the founder blocked and a redo chunk of 18 minutes and about 6 M tokens. Placed right after the broker steps, they would have found it before the engine and run-file work.
5. **A subagent broke the no-git-writes rule.** It ran `git rm --cached`, and the staged deletion ended up inside the spec commit `217f9cc`. The approval hook didn't stop it.
6. **Chunk 3 was too large:** two big steps and 22 files in one context.

## Proposed improvements (ordered by time saved)
1. **No `&& ./check.sh` in step Checks [P].**
   - A step's Check is only its own pytest and lint commands.
   - Each subagent runs `check.sh` once at the end of its chunk; the main session checks the subagent's work by running only the pytest part.
   - `verify-plan` runs `check.sh` once.
   - Needs edits to `implementation-planner`, the implement skill's Chunks 5, and `verify-plan.py` (also strip the suffix in older plans).
   - Saves about 40 minutes per spec.
2. **Run tests in parallel with `pytest-xdist -n auto` in `check.sh` [P].** Estimate 165 s → about 30–40 s on 12 cores. Not measured; tests that share Docker or ports need checking first. It makes every remaining run cheaper.
3. **The reviewer reuses `verify-plan` output [P].** `verify-plan` writes its output with a hash of the working tree; the reviewer runs it again only when the hash differs. This keeps the rule that the reviewer only trusts output it can check. Saves 6–22 minutes.
4. **Subagent rules: checks in the foreground [P].** No Monitor or background runs for checks, and stop every background job before reporting. One line in the implement skill's Multi-agent 7.
5. **Planner changes [P]:**
   - Search for callers and pinned expectations when a signature, module or param changes, and list those files in `Files`.
   - Put invariant and property tests right after the core they test.
   - Cap a chunk at about 12 files.
6. **Block `git rm`, `git add` and `git restore --staged` for subagents** in the hook. It's worth checking why the hook didn't fire for that subagent.

Items 1 and 2 together should bring a spec like this from about 140 minutes to about 70, with no change to what gets checked. Item 2 adds a dependency and needs the founder's go-ahead; item 5 is an edit to the planner skill.
