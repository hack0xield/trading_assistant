# Plan: one verify-plan run per review round, Opus implementers by kind of task

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when 4.2 is measured, together with `report.md` (the B2-run-viewer session review it acts on). The result lives in the skills, docs and script named in the steps.

- Branch: `tooling/verify-plan-and-opus` · Workflow: single-agent, main session
- Status: implemented; 4.1 passes (2026-12-11); 4.2 waits for the next spec implemented after the merge, then delete this plan and `report.md`

## 1. Problem

- **1.1** From round 2 on, `verify-plan.py` ran twice per review round on the same tree. The main session ran it after each fix round (implement skill, Review 3), and the reviewer ran it again (`reviewer.md` 2). B2-run-viewer had 9 runs of about 7 min each, 4 of them repeats, about 28 min (`report.md` 5, 9.2).
- **1.2** Implementers run on Sonnet and reach Opus only on the escalation triggers. On B2-run-viewer, Sonnet fix round 1 had 9 fixes, one of them an open-ended speed target. It hit `maxTurns` (81 of 80) and needed an Opus continuation (`report.md` 9.4). The founder wants Opus chosen by the kind of task, not only on a trigger (2026-12-11).

## 2. Target behaviour

- **2.1** `verify-plan.py` runs once in the main session (Checks, before review round 1), then once per review round, inside the reviewer. After a fix round, the main session reruns only each fixed step's own `Check` (Chunks 3) and calls the reviewer.
- **2.2** An `implementer` runs on Opus when its task does one of these (founder, 2026-12-11):
  - fixes something broken: a plan step that fixes a bug or wrong behaviour in existing code, every review fix round, and the existing escalation after a failed step (Chunks 4);
  - has a performance criterion: a time or memory budget, e.g. within 1 s or 300 MiB;
  - is heavy algorithmically;
  - the planner marked it `opus`.
- **2.3** Who decides:
  - For chunks, the planner. It ends the chunk's range with `opus` in the `Chunks:` line when a step in it fixes something broken, has a performance criterion or has heavy algorithmic work: `Chunks: 2.1–2.2 | 2.3–2.4 opus | 2.5`.
  - For fix rounds, the main session: always Opus.
  - For wave steps (`multi-agent`), the main session: by the same kinds, from the step's `Covers:` criteria and `Do:`.
- **2.4** A Sonnet chunk keeps the escalation triggers. A chunk already on Opus has nothing to escalate to: on a trigger its step is marked `[!]` and taken to the founder.
- **2.5** `check-spec.py` accepts `opus` at the end of a chunk range and ignores `sonnet`, which older plans use. Any other model fails.

## 3. Steps

### 3.1 [x] implement skill
- Do: Chunks 1, 3 and 4, Multi-agent 3, and Review 3 follow 2.1–2.4.
- Files: `.claude/skills/implement/SKILL.md`
- Check: `grep -cF "model: opus" .claude/skills/implement/SKILL.md` gives 4 or more.

### 3.2 [x] Planner and docs
- Do:
  - In `implementation-planner`, replace "Chunks name no model" with the 2.3 rule.
  - In `docs/README.md` 8.11, describe `opus`.
  - In `.claude/agents/README.md`, update rows 4 and 35, and add a dated Why line for both changes.
- Files: `.claude/skills/implementation-planner/SKILL.md`, `docs/README.md`, `.claude/agents/README.md`
- Check: `grep -rnF "Chunks name no model" .claude docs/README.md` finds nothing.

### 3.3 [x] check-spec.py accepts opus
- Do: in `check_chunks`, accept `opus` and `sonnet` and refuse any other model. Add tests.
- Files: `.claude/hooks/check-spec.py`, `.claude/tests/test_check_spec.py`
- Check: `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests/test_check_spec.py`

## 4. Done when

- **4.1** Every step's Check passes, the `.claude/tests` suite passes, and `check-spec.py` passes on every folder in `docs/specs/backtester/`.
- **4.2** On the next spec implemented after the merge, measured by `session-review`:
  - `verify-plan.py` runs 1 + the number of review rounds times;
  - fix rounds and the chunks the planner marked `opus` ran on Opus, and no fix round hit `maxTurns`;
  - fix rounds per review round and cost per criterion are compared with B2-run-viewer (4 fix rounds; $0.38 for the implement run). The extra Opus cost is weighed against the rounds it saved.

## 5. Rejected

The founder dropped these proposals from `report.md` on 2026-12-11. Don't propose them again without new evidence (`session-review` Limits 5):
- **5.1** 10.2, behaviour rules with ties and limits settled before the plan.
- **5.2** 10.3, fix prompts that give the finding and the rule but no design.
- **5.3** 10.4, splitting a fix round with an open-ended target: replaced by Opus for every fix round (2.2).
- **5.4** 10.5, agreed edits outside `Files` being non-blocking (raised twice: B1-mz-e50-core 10.4, B2-run-viewer 10.5).
- **5.5** 10.6, Finish giving a spec-sync prompt and a fresh `local` link.
- **5.6** 10.7, in-run answers applying only to the run.
- **5.7** 10.8, the `session_metrics.py` fixes.
