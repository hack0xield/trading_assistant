# Work report: T1 and T2 (reviewer and writer agents, guard fixes)

- Date: 2026-11-28 · Branch: `feature/reviewer-writer-agents` (cut from `docs/planning-structure`)
- Plans: `docs/dev/T1-agent-suite-reviewers-writers.md` (done), `docs/dev/T2-guard-fixes.md` (done)
- Purpose: input for a later session on improving the agent workflow. Times are UTC, taken from the session transcript.

## 1. What was delivered

1.1 Four new agents in `.claude/agents/`: `test-writer`, `plan-verifier`, `architecture-reviewer`, `doc-writer`.
1.2 `.claude/hooks/agent-guard.sh`: four new roles; `..` blocked in Write/Edit paths for all roles; `git merge` no longer matches `git merge-base`; read-only roles block commands that re-parse a string as shell code (`sh -c`, `eval`, `trap`, `xargs sh`…); a `>` inside single quotes is allowed only for one simple read-only command with no backslash.
1.3 `.claude/hooks/agent-guard.test.sh`: 217 cases, 0 failed.
1.4 `implementer.md`: the test-writer checks coverage after the implementer; the implementer fixes code exposed by failing tests and never weakens them.
1.5 ADR-0006 and docs layout: `docs/dev/architecture.md` and `docs/guides/` are owned by the doc-writer (`docs/README.md` §1, §6.4; `dev-plan.md`; `CLAUDE.md`).
1.6 `.claude/agents/README.md`: workflow order, plan-file contract (tooling items are `done` when all criteria pass, not on merge), guard section, rule sources S11–S22, known gaps.

## 2. Timeline

| Phase | Start–end (UTC) | Duration | Agent runs |
|---|---|---|---|
| Research (3 researchers in parallel) | 15:53–15:57 | 4 min | 3 |
| T1 plan + 4 founder decision rounds | 15:57–16:30 | 33 min | planner 1 (+4 follow-ups) |
| T1 execution, verification, review | 16:20–16:37 | ~17 min | plan-verifier 1, architecture-reviewer 1 |
| T2 plan | 16:38–16:43 | 5 min | planner follow-up |
| T2 execution + test-writer | 16:43–16:46 | 3 min | test-writer 1 |
| T2 verify/review, round 1 → re-plan | 16:46–16:55 | 9 min | 2 + planner |
| T2 round 2 → re-plan + plan-Check fix | 16:56–17:08 | 12 min | 2 + planner ×2 |
| T2 round 3 → re-plan | 17:08–17:18 | 10 min | 2 + planner |
| T2 round 4 (passed) + doc-writer | 17:19–17:27 | 8 min | 3 |
| Usage limit hit, wait, context compaction | 17:44–19:56 | ~2 h | — |

2.1 Active work: about 1 h 35 min. T2 alone took 50 min, of which about 40 min were three failed review rounds.
2.2 Totals: 14 subagent runs (3 researcher, 5 plan-verifier, 5 architecture-reviewer, 1 test-writer, 1 doc-writer, plus 1 planner with 8 follow-up messages).
2.3 The 5-hour usage limit was hit at 17:44, right after the work finished. The session was then compacted and the user's last question was answered twice.

## 3. Issues

### 3.1 The cycle: T2 needed 4 review rounds and 3 re-plans

3.1.1 **What happened.** The user reported a false block: read-only agents were blocked from commands with `<` or `>` inside a quoted grep pattern. The fix relaxed the redirect check for single-quoted text. Every relaxation opened a new write bypass, and each architecture review found one:

| Round | Blocking finding | Re-plan |
|---|---|---|
| 1 | Re-parse forms not blocked (`trap`, `script -c`, `flock -c`, `ssh`, `make --eval`); comments and heredocs confuse the quote scan | Block re-parse forms; allowlist approach |
| 2 | Deleting text before the scan re-paired a backslash and hid a `>` | Scan the original command; reject any backslash; replace null redirects with a space |
| 3 | A function definition named after an allowed command passed the first-word check | Single simple command only (`re_quote_simple`) |
| 4 | None blocking (quadratic scan time, README overclaim) | Fixed in place: 2000-char cap, skip the scan when there is no `>` |

3.1.2 **Root cause.** A small usability fix turned into writing a shell parser in bash regex inside a security boundary. Regex over shell text can't be made safe by adding cases; each round only closed the bypass the reviewer found.
3.1.3 **What would have stopped it earlier.**
- Decide the approach before planning: accept the false block (a workaround exists: `grep -F`, or no quotes), or go straight to the narrowest allowlist, or move enforcement to Claude Code permission deny rules or a sandbox.
- Set a stop rule in the plan from the start (for example "after 2 failed review rounds, stop and ask the founder"). T2 got its stop rule (6.8) only in round 3.
- Write the bypass probes first (a red-team test list), before the fix, not after each review.

### 3.2 Brittle plan Checks

3.2.1 Some `Check` commands grep for exact wording. When a later step reworded the same text, the earlier Check failed (T2 3.5, 3.6), and verifiers had to accept a "superseded" PARTIAL.
3.2.2 One Check could never pass: GNU grep treats `$` in the middle of a pattern as an anchor. The planner fixed it with `grep -F` after a round trip.
3.2.3 Improvement: the planner should prefer behaviour checks (run the guard, run the test suite) over text greps, use `grep -F` for literal text, and not write Checks that a later step in the same plan will invalidate.

### 3.3 Verifier and reviewer runs left items NOT VERIFIABLE

3.3.1 The plan-verifier and architecture-reviewer ran in parallel, so criterion 4.7 ("the reviewer reports no blocking finding") was NOT VERIFIABLE in every verifier report.
3.3.2 The verifier was not given the test-writer report, so T2 3.7 and 4.6 were PARTIAL each round.
3.3.3 Improvement: run the architecture-reviewer first and pass its report and the test-writer report to the plan-verifier, or move reviewer-gate criteria out of the verifier's scope.

### 3.4 Agent prompts broke the repo's own rule

3.4.1 The T1 architecture review found two blocking issues: the new agent prompts restated CLAUDE.md safety and product rules, which `.claude/agents/README.md` forbids. The planner wrote them into the plan; the main session copied them into the prompts.
3.4.2 Improvement: the planner's plan for agent prompts should cite the "rules are not written in prompts" rule as a constraint with a Check.

### 3.5 Main session as executor

3.5.1 The implementer's guard blocks `.claude/agents/` and `.claude/hooks/`, so the main session executed both plans itself. All edits and checks ran in the main context. This added to context size (compaction) and usage.
3.5.2 Improvement: decide whether tooling work gets its own executor role, or accept the main session for it and keep plans smaller.

### 3.6 Communication issues

3.6.1 I presented "done = merged" as settled when it was only a planner proposal. The user corrected it: done means all criteria pass, merged or not.
3.6.2 One of my T1 questions (about step markers) was unclear; the user had to ask what it meant.
3.6.3 T1 needed four user decision rounds (test ownership, docs layout, doc-writer order, done rule). They were real decisions, but they could have been asked in one batch.
3.6.4 The user's last question was answered twice because of the usage limit and the compaction.

### 3.7 Permission prompts in auto mode (unresolved)

3.7.1 The user got confirmation prompts in auto mode, which blocked the flow while they were away.
3.7.2 Likely cause, not verified: edits to `.claude/agents/`, `.claude/hooks/` and `CLAUDE.md` are configuration that controls agent permissions, and auto mode still asks for those. `.claude/settings.json` also asks before `git commit` and `git push`.
3.7.3 Next step: record which prompts appear, then check whether allow rules in `.claude/settings.json` can remove the ones that are safe.

### 3.8 Smaller issues

3.8.1 A guard false positive (`git merge` matched `git merge-base`) blocked the plan-verifier in T1. It was found and fixed, with tests.
3.8.2 The `engineering-insights` rule "never reword" conflicted with rewriting the uncommitted T2 INSIGHTS entry in place (T2 6.6). It was resolved by rewriting the entry, since it was never committed.
3.8.3 A researcher report quoting Claude Code docs (`bypassPermissions`) triggered a harness injection warning. It was noise, not an attack.
3.8.4 Usage: 14 subagent runs, including 5 opus/high architecture reviews, used up the 5-hour limit.

## 4. Known gaps left open

4.1 Commands can still write files without `>`: `cp` (implementer), `rg --pre`, `sort -o`, `uniq in out`, `git --output`, `find -fprint`, `sed -n 'w f'`, `python3 -c` (read-only roles).
4.2 `echo x=>f` is not detected; `/./` in paths is not normalised (from before T2).
4.3 The test-writer's Bash writes are not path-checked.
4.4 Closing these needs a sandbox or permission deny rules, not more regex. See `.claude/agents/README.md` "Known gaps".

## 5. Suggested topics for the improvement session

5.1 Move write protection from the regex guard to Claude Code permission deny rules or a sandbox; keep the guard as a second layer.
5.2 Add a default stop rule to the plan template: after 2 failed review rounds, stop and ask the founder.
5.3 Planner Check style: behaviour checks first, `grep -F` for literal text, no Checks that a later step invalidates.
5.4 Fix the review order: architecture-reviewer → plan-verifier, with all earlier reports passed in.
5.5 Batch founder questions into one round, with each decision stated as a proposal until the founder confirms it.
5.6 Use cheaper models or lower effort for re-review rounds that check one fix.
5.7 Decide on a "Tooling (T)" row in `dev-plan.md` §7 and an executor for tooling plans.
5.8 Collect the auto-mode prompts and decide on allow rules.
