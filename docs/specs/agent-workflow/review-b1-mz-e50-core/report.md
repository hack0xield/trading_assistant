# Session review: B1-mz-e50-core implement run

Measured with `session_metrics.py docs/specs/backtester/B1-mz-e50-core --row` and one-liners on the transcripts, 2026-12-11. Times are Kyiv (UTC+2). Founder's question: should `implementer` move from Sonnet to Opus, since the reviewer keeps sending work back?

## 1. Short answer

1.1 **Keep Sonnet.** Of the 4 blocking findings, 2 were Sonnet code or test gaps (R1.1, R2.1). The other 2 were not the implementer's fault: R1.2 was a spec problem that Sonnet itself reported at 22:58, and R1.3 was a clash between two rules after Sonnet obeyed its own rule. Each fix round passed first time (1.2 and 2.4 min, $0.53 together). The Opus reviewer also missed R2.1 in round 1. At the measured price ratio, Opus implementers would cost about $4.4 more and save at most round 3 (about $2.4 and 10.5 min). See 7.4.
1.2 The run took 87 min and cost $15.23 for 44 criteria: $0.35 per criterion, against $0.38 on B1-execution (Opus chunks). It is the fastest run so far per criterion (2.0 min). The review loop (rounds 1–3, fixes, `verify-plan` reruns, the founder question) took 33 of the 87 min, and the reviewers cost $6.63, more than all implementers together ($5.23).
1.3 The biggest waste was review rounds, not implementer quality: 2 of 4 blocking findings could have been avoided by the flow (9.1, 9.2), and the other 2 were unasserted clauses of a criterion (9.3, 9.4). The cheapest fix is that the implementer reports which test asserts each clause of each criterion (P2).
1.4 The last tooling change worked: the fast `check.sh` tier (about 15 s) kept checks out of the implementers' wall time, suite calls fell to 13 (from 16 and 22), and there were no compactions or escalations.

## 2. Run

2.1 Spec `docs/specs/backtester/B1-mz-e50-core/`: 44 criteria (AC-1–AC-44; the script said 45 before its fix, see 9.6), status `done`. Plan `0893ae0`: 7 steps, `Workflow: single-agent`, `Chunks: 2.1–2.3 | 2.4 | 2.5–2.6 | 2.7`.
2.2 Sessions, in `~/.claude/projects/-home-epershyn-Documents-trading-assistant-v2/`:
  - `de177629-….jsonl`: the implement session, 22:42:06–00:09:08 (20:42–22:09 UTC), with 9 subagents in `de177629-…/subagents/`. After the merge it went on to the Close commit and the server deploy (00:16–00:23), which is outside the window.
  - `85602b89-….jsonl`: `spec-creator` for the AC-19 and AC-10 rewording, 00:10–00:15 (22:10–22:15 UTC), $1.03. It ran on `main` after the merge, so the script did not count it.
2.3 Diff `fa85a91..6feea75`: 56 files, +3,780 / −153, merged as `22682de` and closed in `7329881`.

## 3. Against earlier runs

| Spec | Criteria | Wall min | Wall / crit | Cost / crit | Cache read / crit | Suite calls | Review rounds | Blocking findings | Implementer model |
|---|---|---|---|---|---|---|---|---|---|
| B1-execution | 61 | 139 | 2.3 | $0.38 | 0.73 M | 21 | 1 | not in row | Opus (`general-purpose`) |
| B1-costs-margin | 30 | 157 | 5.2 | n/a | 1.12 M | 16 | 3 | 4 | Sonnet |
| B1-run-store | 57 | 186 | 3.3 | n/a | 0.78 M | 22 | 2 | not in row | Sonnet |
| **B1-mz-e50-core** | 44 | 87 | 2.0 | $0.35 | 0.76 M | 13 | 3 | 4 (2 from the implementer) | Sonnet |

3.0 B1-costs-margin has 30 criteria, not the 40 in its own report and the old baselines row: the script counted criteria cited from other specs (9.6, fixed 2026-12-11).
3.1 Between B1-run-store and this run, `test-time-budgets` added the fast/full `check.sh` tiers. Implementers ran `check.sh` 7 times, each counted at 0 min in the script.
3.2 Only one run had Opus chunks, and it had 1 round. Sonnet runs had 2–3 rounds. In this run, 2 of the 4 blocking findings would have come up with any implementer (9.1, 9.2). In B1-costs-margin, the costliest chain started from a fix that the main session pushed (its report, 9.2). So the round count alone does not show that the model is the cause.

## 4. Against open targets

4.1 `implement-chunks` 4.2, a `Chunks:` line that `check-spec.py` accepts: **met** (22:42:13, before the branch was created).
4.2 `implement-chunks` 4.2, main context under about 100k with no compaction: **not met**. The mean was 114k and the max 163k, with 0 compactions (B1-costs-margin: 120k mean).
4.3 `implement-session-review` 4.5, `check.sh` at most about 10 runs: **not met**, with 13: 7 from implementers, 3 from the main session's `verify-plan` and 3 from the reviewers' `verify-plan`.
4.4 4.5, no subagent alive after its report: **met**. Each subagent's last record comes before the main session's next call (2.2 timeline). The only task notification (23:26:26) is the main session's own `verify-plan`.
4.5 4.5, no chunk averaging over about 120k: **not met**. Chunk 2.5–2.6 averaged 155k, with a max of 227k.
4.6 4.5, cost per criterion about $0.19: **not met**, $0.35.
4.7 4.5, no more blocking findings or fix rounds than B1-execution (1 round, 0 fix rounds): **not met**. There were 4 blocking findings and 2 fix rounds.
4.8 4.5, escalations listed with their triggers: **met**, 0 escalations. The highest turn count was 54 of 80, and no step failed 3 times.

## 5. Time

| Phase | Kyiv | Min |
|---|---|---|
| Start (read spec and plan, branch) | 22:42:06–22:42:55 | 0.8 |
| Chunk 2.1–2.3 | 22:42:55–22:58:06 | 15.2 |
| Chunk 2.4 | 22:58:35–22:59:48 | 1.2 |
| Chunk 2.5–2.6 | 23:00:16–23:15:12 | 14.9 |
| Chunk 2.7 (incl. local deploy, 77 s run C, rerun) | 23:16:19–23:22:39 | 6.3 |
| Main-session re-checks between chunks | 22:58–23:16 | 2.1 |
| `verify-plan` 1 (background) + result docs | 23:22:39–23:26:35 | 3.9 |
| Review round 1 | 23:26:35–23:33:35 | 7.0 |
| Fix round 1 | 23:33:57–23:35:09 | 1.2 |
| Founder blocked (AC-19 question) | 23:35:09–23:38:56 | 3.8 |
| `verify-plan` 2 | 23:39:06–23:42:37 | 3.5 |
| Review round 2 | 23:42:46–23:50:19 | 7.6 |
| Fix round 2 | 23:50:33–23:52:55 | 2.4 |
| `verify-plan` 3 | 23:53:33–23:57:02 | 3.5 |
| Review round 3 | 23:57:08–00:01:06 | 4.0 |
| Finish report, then founder idle, chart question, commit | 00:01:06–00:09:08 | 8.0 |

5.1 Coding took 37.6 min, the review loop from round 1 to the end of round 3 took 33.0 min, and checks inside chunks took about 0 min of `check.sh` (fast tier). The longest commands inside the chunks were in "other": 4 min in chunk 1 (the 2,500-seed ZigZag comparison) and 4 min in chunk 4 (deploy and runs).
5.2 Full-suite runs: implementers 7 (`check.sh` fast; chunk 2.7 ran it twice), main session 3 (`verify-plan`, each running `check.sh --full`, about 3.5 min), reviewers 3 (`verify-plan`, in the background).

## 6. Tokens and cost

| Agent | Model | Turns (max) | Min | Ctx mean / max | Cost |
|---|---|---|---|---|---|
| main | Opus | 64 | 87 | 114k / 163k | $3.38 |
| chunk 2.1–2.3 | Sonnet | 37 (80) | 15.2 | 113k / 168k | $1.62 |
| chunk 2.4 | Sonnet | 11 (80) | 1.2 | 51k / 61k | $0.25 |
| chunk 2.5–2.6 | Sonnet | 54 (80) | 14.9 | **155k / 227k** | $2.40 |
| chunk 2.7 | Sonnet | 25 (80) | 6.3 | 52k / 66k | $0.43 |
| fix 1 / fix 2 | Sonnet | 11 / 15 | 1.2 / 2.4 | 40k / 47k | $0.21 / $0.32 |
| review 1 / 2 / 3 | Opus | 30 / 34 / 41 | 7.0 / 7.6 / 4.0 | 103k / 133k / 106k | $2.07 / $2.51 / $2.05 |

6.1 By model (cost-state of `de177629`): Opus $11.00, Sonnet $5.22, Haiku $0.02. The rate per weight unit is Opus 2.875 and Sonnet 1.555 per million, a ratio of **1.85**.
6.2 Outliers:
  - Chunk 2.5–2.6 averaged 155k context and cost 46% of the implementer cost for 2 of 7 steps. Step 2.5 covers 15 criteria, and step 2.6 searched 20 three-month windows for a golden case.
  - Review round 2 averaged 133k.
  - The main session averaged 114k.
  - No cold start went over 15 turns (the highest was 12, chunk 2.5–2.6), and no agent came near `maxTurns`.

## 7. Agent quality

7.1 **Implementer** (Sonnet, 4 chunks and 2 fix rounds):
  - 7 of 7 steps were done, with no `[!]`. Each step Check passed when the main session reran it: 6 pytest runs, 0 failed.
  - Fix rounds passed first time. Fix 1 changed tests only. Fix 2 changed `config.py` for R2.1 and 4 test files.
  - Files outside `Files`:
    - `datasets/cme_margins.json` was written in 2.6, not 2.7, and reported. The golden harness needs it, which the plan missed.
    - `test_bt_data.py` was correctly not edited. Chunk 4 reported it under "Needs change outside Files".
  - Rule breaks: none found (no git writes, no plan edits, no stray background jobs). One soft miss: chunk 1 saw that the code reads AC-19 more strictly than its text ("AC-19 says 'before'; this reads it more strictly", hand-back 22:58:06). It wrote this as an API note instead of stopping on a spec problem (`implementer.md` rule 9).
  - Quality evidence:
    - Chunk 1 found MT5 incremental-recalculation cases with a 2,500-seed random-walk comparison. It also found that the plan's `iconv` command (plan 1.3) was wrong and that spec 6.12 needed a correction.
    - Chunk 4 measured peak RSS and checked the rerun's byte-identical `metrics.json`.
  - Misses: R1.1 (AC-29's schema not asserted, step 2.5) and R2.1 (AC-30's message for duplicate and empty lists, step 2.4). Both are criterion clauses with no assertion, not wrong logic in the parts that were tested.
7.2 **Reviewer** (Opus, 3 rounds, 18.6 min, $6.63):
  - Round 1 had 3 blocking findings:
    - R1.1 test gap, upheld.
    - R1.2 spec, upheld (the founder chose "at or before").
    - R1.3 scope, rejected `[-]`. The rejection held: round 3 agreed that "its reason stands".
  - Round 1 also had 3 non-blocking findings, including a tautological bound test (`test_zigzag.py:175`), a real catch.
  - Round 2 had 1 blocking finding, R2.1 requirement, which is real. Round 1 missed it on the same code. It also had 5 non-blocking test gaps.
  - Round 3 had 0 blocking and 1 non-blocking, a repeat of 6.8, which fix 2 had reported as not buildable.
  - Each round reran `verify-plan`, as `reviewer.md` 2 requires.
7.3 **Inputs**:
  - Spec: AC-19 "before" against source §8.4/§9. The problem was reported at 22:58 but handled at 23:34 (9.1). AC-10 was reworded into D-11 after the run.
  - Plan:
    - The `iconv` command in 1.3 was wrong.
    - `cme_margins.json` was in the wrong step.
    - Chunk 2.5–2.6 holds 2 large steps (about 26 files), against 8.11's "at most one large step or about 12 files".
    - AC-29's Verification line pointed at tests that only build the params, so `verify-plan` passed without a schema test.
7.4 **Sonnet vs Opus**, from this run:
  - Sonnet implementer tokens cost $5.22. The same tokens on Opus would cost about $9.66 (×1.85), or **+$4.4**, 29% of the run.
  - R1.2 and R1.3 would still have made round 1 blocking, so round 2 runs either way.
  - Opus implementers could at best have avoided R2.1, and with it fix round 2, `verify-plan` 3 and round 3: 23:50:33–00:01:06, **10.5 min and $2.37** in subagent cost (main-session share not measured). That assumes Opus would have tested every clause of AC-30, but the Opus reviewer missed that same clause in round 1.
  - Net: Opus costs about $2 more per run to save at most about 10 min. The finding pattern (unasserted clauses) is cheaper to fix in the process (P2).

## 8. Workflow issues

8.1 Founder prompts:
  - `/implement`: expected.
  - AC-19 answer at 23:38: expected, but late (9.1).
  - "What mz0, mz100 and e50 on chart?" at 00:06: a question the flow should have answered. The Finish report sent the chart link without saying what the lines mean.
  - "commit and merge to master": expected.
  - After the window:
    - "reword the spec as needed now": expected.
    - "skip manual checks and close the feature. Commit it.": the founder overrode the plan 1.11 gate.
    - The server deploy and margin import: the founder's request, outside `implement`.
8.2 Approvals: 2. `git switch -c` (22:42:16, 8 s) is a minor false positive, since `CLAUDE.md` lets the main session create branches itself. `git commit` was expected.
8.3 Compactions: 0. Background work: the main session's `verify-plan` 1 and the reviewers' `verify-plan` runs, all finished.
8.4 The main session wrote the result docs before round 1 (23:23), against `docs/README.md` 3.5. Round 1 raised this as non-blocking finding 4. No rework followed.
8.5 Rules in conflict: `implement` Chunks 3 says the main session makes an agreed edit outside `Files`, and `reviewer.md` says any changed file outside `Files` is blocking (9.2).

## 9. Specific problems

9.1 **The AC-19 spec problem was carried as a deviation for 36 min.**
  - What happened: chunk 1 reported it at 22:58:06. The main session passed it to round 1 as "deviation 2". Round 1 made it blocking R1.2 at 23:33. The founder was asked at 23:34 and answered at 23:38:56. `spec-creator` ran at 00:10 ($1.03).
  - Cost: one blocking finding, a 3.8 min founder block after fix round 1, and R1.2 carried open through rounds 2 and 3.
  - Cause: the implementer had no report field for spec problems, so the note sat among the API notes. Files: `implementer.md` rule 9 and the report format; `implement` Chunks 3.
9.2 **R1.3 was a scope false positive.**
  - What happened: chunk 4 correctly refused to change `tests/test_bt_data.py`'s expected set and asked for it. The main session made the change (23:22:46). Round 1 marked it blocking scope (`reviewer.md` 58), and the main session rejected it.
  - Cost: one finding line in 3 rounds. It was one of three reasons round 1 was blocking.
  - Cause: `reviewer.md` 5/58 do not know the agreed-edit path in `implement` Chunks 3.
9.3 **R1.1: AC-29's schema was not asserted** (step 2.5, chunk 2.5–2.6).
  - Cost: fix round 1, 1.2 min and $0.21, and part of the reason for round 2.
  - Cause: AC-29's Verification line named tests that only build the params, so `verify-plan` passed. The step's test list did not name the schema either.
9.4 **R2.1: AC-30's message for duplicate and empty lists** (step 2.4, chunk 2.4).
  - Cost: fix round 2, `verify-plan` 3 and round 3, 10.5 min and $2.37 plus main-session turns.
  - Cause: the generic checks ran before the required-timeframes check. The step's tests covered only one, three or distinct wrong timeframes. The round 1 reviewer missed it too.
9.5 **Chunk 2.5–2.6 was too large.**
  - Cost: 155k mean context and $2.40, against $0.25–$1.62 for the other chunks.
  - Cause: the planner put two large steps in one chunk, against `docs/README.md` 8.11. `check-spec.py` does not count `Files` per chunk.
9.6 **`session_metrics.py` gaps**, each a manual correction in this review:
  - It counts 45 criteria where there are 44.
  - Its diff covers only the last branch commit (2 files) after a branch that was merged twice; the real diff is 56 files.
  - Its window ends at the last branch record, so it leaves out the spec-fix session `85602b89` and the Close commit.
  - It lists an orphan `.meta.json` ("Chunk 5: step 2.8 backup scripts", a revived agent with no transcript) as skipped. This is test-time-budgets AC-30 working as specified, not a gap.

## 10. Proposals [P]

10.1 **[P] Keep `implementer` on Sonnet.** No change to `.claude/agents/implementer.md`. Saving: about $4.4 per run of this size, against at most 10.5 min that Opus might save (7.4). Look at this again if a run shows a Sonnet step that fails on logic (not on a missing assertion) or hits an escalation trigger.
10.2 **[P] A clause-to-test line in the implementer's report.** In `.claude/agents/implementer.md`, add a rule: every clause of each `Covers:` criterion (each named value, range, default, message and order) has an assertion. Add a report line per step: `Criteria: AC-n → <test names>; clause without a test: <list or none>`.
  - It targets R1.1, R2.1 and the 7 non-blocking test gaps of rounds 1–3.
  - Saving in this run, together with 10.3 and 10.4: one review round instead of three, 23:39:06–00:01:06, **22 min and $5.09** of subagent cost (rounds 2–3 and both fix rounds), plus main-session turns (not measured).
  - Cost: some extra Sonnet turns per chunk (not measured).
10.3 **[P] A `Spec problems:` line in the implementer's report.** In `.claude/agents/implementer.md`, add the line: `Spec problems: <criterion or decision the code does not follow as written, or none>`. In `.claude/skills/implement/SKILL.md` Chunks 3, an entry there goes to the founder at once, while the next chunk runs.
  - Saving: R1.2 would have been settled about 35 min earlier, without a blocking finding, and the 3.8 min founder block would not have happened. It also removes one reason for a second round.
10.4 **[P] Agreed edits outside `Files` are expected scope.** In `.claude/agents/reviewer.md` 5 and the `blocking` definition, a file outside `Files` that the review prompt lists as an agreed "Needs change outside Files" edit, with its reason, is a non-blocking note.
  - Saving: one false blocking finding per case, here R1.3. With 10.2 and 10.3, round 1 would have had no blocking finding.
10.5 **[P] Check chunk size in `check-spec.py`.** Warn when a chunk's steps list more than about 12 `Files`, per `docs/README.md` 8.11.
  - Saving: chunk 2.5–2.6 would have been split. Its 155k mean context makes it the costliest Sonnet chunk ($2.40). The size of the saving is not measured.
10.6 **[P] Fix `session_metrics.py`** (9.6):
  - count `**AC-n**` IDs once each;
  - take the diff from the merge-base to the branch's last merge;
  - add sessions on `main` that touch the spec folder up to its Close commit.
  - Saving: about 3 manual corrections per review.
10.7 **Keep:**
  - Sonnet chunks: 0 escalations, every Check passed on rerun, and real defects found in the inputs (plan 1.3's command, spec 6.12).
  - The fast `check.sh` tier: implementers spent about 0 min in `check.sh`.
  - The Opus reviewer: R2.1 and the tautological bound were real catches.
  - Asking the founder through `AskUserQuestion` while a fix round runs.
