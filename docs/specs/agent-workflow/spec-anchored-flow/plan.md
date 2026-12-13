# Plan: spec-anchored flow — cited spec reads, a spec reviewer beside a code reviewer, specs kept in sync with code

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when done; the result lives in `.claude/`, `docs/README.md` and the root `CLAUDE.md`.

- Branch: `tooling/spec-anchored-flow` · Workflow: single-agent, main session (the steps change the `implement` skill itself)
- Status: draft, for the founder's review (2026-12-13). Items marked **[P]** are proposals; §5 lists the open ones.
- Lands after `B4-mcp` is merged; `B4-mcp` finishes under the current rules.
- Adds no check run: no new script, script mode or rerun. The review checks below are reading the diff the reviewer already reads.

## 1. Problem

- **1.1** The founder's layers (2026-12-13): `main-spec.md` splits the work into blocks → a `spec.md` per block holds the needs and its ACs, and is permanent → `plan.md` says how to meet the ACs, never restates the needs, and is deleted once built → `implement` builds the plan and makes the low-level decisions; its `implementer` agents exist only to split a large job's context into chunks → review checks the work. Spec and code must stay in sync: when code changes later, the old spec is updated.
- **1.2** Plans cite the needs by ID ("the read tools of 5.1", "one per break kind of AC-21", "spec 7.2"), but no rule says who reads the cited text. `implementer.md` never tells the agent to read the spec, yet its Rule 9 asks it to judge spec problems against criteria it hasn't seen. The `implement` session reads the whole spec, `docs/architecture.md` and every item the spec cites at Start.
- **1.3** The `implementer` stops at a question (Rule 9), though the plan is already defined and its answers come late.
- **1.4** One reviewer in one context covers source requirements, criteria, correctness, rules, tests and scope (`reviewer.md` Method 1–5). The founder finds that too much for one step.
- **1.5** Sync has a rule (`docs/README.md` 5.4 notes) that nothing makes happen. The worker that changes what a `done` spec pins may not write any `spec.md` (3.4, root `CLAUDE.md`), so it can't add the note. Nothing checks that a `done` spec was only appended to, so a worker could edit or delete a criterion to make its code pass.

Practices behind §2 (research of 2026-12-13):
- Builders read what their task cites. Kiro's task execution reads the criteria in `requirements.md`, and Superpowers' plans carry a `Spec:` path because "executors read both".
- A plan step is "unambiguous, not complete" (Superpowers `writing-plans`).
- Workers make rulings, not stalls (Superpowers `subagent-driven-development`).
- Spec compliance and code quality are reviewed apart (Superpowers). The evaluator gives a hard verdict per criterion (Anthropic, harness design 2026).
- Specs are kept spec-anchored, not only spec-first (Böckeler, martinfowler.com 2025).

## 2. Target behaviour

### 2.1 Spec (`spec-creator`)

- **2.1.1** Each criterion states its observable result with the values a test asserts (numbers, texts, shapes), or cites the spec section that holds them. It is a self-check, not a script: "could a test be written from this criterion and the items it cites alone?"

### 2.2 Plan (`implementation-planner`)

- **2.2.1** The plan never restates a need. It cites it: `Covers:` lists the step's ACs, and `Do:` and Constraints cite spec sections and items by ID (`spec 5.1`, `AC-21`, `D-2`, `ARCH-4.7`). A citation is the instruction to read that item.
- **2.2.2** A step is unambiguous, not complete: its `Files`, the names, signatures and shapes it fixes for a later step, the ACs it covers and each one's test file (Verification). The mechanism stays guidance (7.13).
- **2.2.3** A step that changes what a `done` spec's item pins names that item in `Do:` (for example "changes `B4-api` AC-12, by AC-7"), so its note (2.4.1) is planned.

### 2.3 Implement (`implement` session, `implementer` agents, test-writer)

- **2.3.1** Cited reads. Of `spec.md` each reads only:
  - the session: the `Status:` line, the Decisions at Finish (for the `docs/architecture.md` changes, 5.3), and the items a review finding cites;
  - an `implementer`: the items its steps or its Open findings cite;
  - the test-writer: the criteria on its steps' `Covers:` lines and the items they cite.

  Never the whole spec. Start no longer reads `docs/architecture.md` or every item the spec cites; the plan's Constraints cite what the steps need.
- **2.3.2** The `implementer` never stops for a question. Where the plan and its cited items leave a choice, or seem to disagree, it decides, builds and reports the ruling with a one-line reason under `Deviations`, beside another mechanism than `Do:`. It stops only when a step fails 3 times (the escalation trigger), or, as a wave step, when the test-writer's test looks wrong. The `implement` session reads the rulings; the reviewer judges them against the spec.
- **2.3.3** The session takes to the founder only what review marks kind `spec`, plus a contract change (7.12) or a new dependency that neither the plan nor its cited items name.

### 2.4 Spec and code in sync

- **2.4.1** When a change makes an item of a `done` spec untrue, whoever makes it adds the 5.4 note to that item and the `- Changed later:` header line, without asking the founder, and lists it in its report. That can be an `implementer` agent or the `implement` session. The note cites the item of the spec being implemented that calls for the change.
- **2.4.2** That note is the only edit anyone but `spec-creator` makes to a `done` spec. The spec being implemented still changes only on its `Status:` line. This is an exception to 3.4 and to the root `CLAUDE.md` rule on requirement docs (founder, 2026-12-13).
- **2.4.3** The reviewer checks this from the diff it already reads (`git diff $B -- docs/specs/` and the changed test files). It blocks, kind `rule`, on:
  - a removed or reworded line in a `done` spec, which is the workaround the founder named;
  - the spec under review changed beyond its `Status:` line;
  - a changed or removed test whose AC citation belongs to another `done` spec, with no note on that AC in the diff;
  - a note whose cited item doesn't call for the change.

### 2.5 Review: `reviewer` for the spec, `code-reviewer` for the code

- **2.5.1** Each round starts two subagents in one message, so the wait is the slower of the two, not their sum.
  - **`reviewer`**, rebuilt to check spec alignment only, on `sonnet` (founder, 2026-12-13):
    - source requirements (Method 1);
    - `verify-plan.py` and every criterion (2);
    - a test per criterion with expected values from the spec (4);
    - decisions kept and contract changes named;
    - scope against the plan's `Files` (5);
    - sync (2.4.3).

    It drops correctness and code rules (Method 3).
  - **`code-reviewer`**, a new read-only agent (`.claude/agents/code-reviewer.md`), on `opus` (founder, 2026-12-13). It is made from what `reviewer` drops; nothing new is added.
    - It reads the diff and the code, never `spec.md` or `plan.md`.
    - It checks correctness and logic holes (Method 3: boundaries, empty data, time zones, error paths, safety checks), regressions in callers and tests of changed code, and the repo rules that apply to the changed files (`CLAUDE.md`, `docs/architecture.md` invariants, the architecture skills `.claude/skills/README.md` lists).
    - It also flags tests that only run the code (Method 4).
    - Each finding comes with a concrete failure scenario (inputs or state, then the wrong result), or it goes under "Unverified". This rule is taken from the built-in `code-review`.
    - The report uses `reviewer`'s format, so the session copies it into Open findings unchanged.
    - Why our own and not the built-in `code-review` skill (founder, 2026-12-13): it lives in the repo and changes only when we change it; it loads our architecture skills; it writes Open-findings rows; `session-review` can measure it.
- **2.5.2** The session writes both lists into Open findings under one round number. `code-reviewer` findings take kind `correctness`, `rule` or `test gap`; `reviewer` keeps `spec`, `requirement`, `test gap` and `scope`. The 4-round limit (8.6) counts rounds. Every round runs both, side by side (founder, 2026-12-13).
- **2.5.3** Round 1 reviews the whole branch against the merge base. From round 2 on, each reviewer reviews only what changed since the last round, plus its own findings of that round (founder, 2026-12-13).
  - The changed files come from a script, not from the session's memory. Before starting the two reviewers, the session runs `python3 .claude/hooks/verify-plan.py --changed <folder>` and passes its output, unedited, to both.
  - The mode already exists and runs nothing. It prints every tracked or untracked file whose content differs from the last passing `verify-plan.py` run, and that run is `reviewer`'s run of the round before.
  - Why the session runs it, not the reviewers: `reviewer`'s own `verify-plan.py` run in the new round replaces the stored run, so a reviewer that asked later could get an empty list.
  - If it exits 2 (no stored run, because the last run failed or the plan changed), that round reviews the whole branch again.
  - `reviewer` still checks every criterion each round through `verify-plan.py`. That run reuses its stored output when nothing changed. So a fix that breaks a criterion elsewhere still fails there.
- **2.5.4** `verify-plan.py` stays the round's one full check, run by `reviewer` as today. `code-reviewer` may run single tests check-only (`uv run --frozen pytest …`), never `verify-plan.py` or the full suite.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [ ] Doc rules
- Files:
  - `docs/README.md`: 3.4, 5.4, 7.13, 8.1, 8.6, 8.7, and a new 8.12 for cited reads;
  - root `CLAUDE.md`: Rules, the note exception; Where things live, `code-reviewer` beside `reviewer`;
  - `.claude/agents/README.md`: flow rows 4 and 6, Who writes what (`reviewer` on `sonnet`, `code-reviewer` on `opus`), and a Why item citing §1's practices.
- Do: write 2.2.1, 2.3.1, 2.3.2, 2.4.1–2.4.2 and 2.5.1–2.5.3 once each, and cite them elsewhere. In 7.13, a ruling or another mechanism is judged against the cited criteria; a spec problem is what review marks `spec`. Each new rule carries a one-line why (5.5).
- Check: `grep -F "8.12" docs/README.md` finds the cited-reads rule; `grep -F "code-reviewer" .claude/agents/README.md CLAUDE.md` finds both.

### 3.2 [ ] Spec and plan skills, plan template
- Files: `.claude/skills/spec-creator/SKILL.md`, `.claude/skills/implementation-planner/SKILL.md`, `docs/specs/_template/plan.md`
- Do: put 2.1.1 in spec-creator's criterion self-check, and 2.2.1–2.2.3 in the planner's step 6 and conflict check. The template's `Do:` hint cites items by ID.
- Check: `python3 .claude/hooks/check-spec.py docs/specs/backtester/B4-api` passes; `grep -F "cite" docs/specs/_template/plan.md` finds the hint.

### 3.3 [ ] `implementer` agent
- Files: `.claude/agents/implementer.md`
- Do:
  - Input: the plan folder; read `plan.md` and the spec items its steps or findings cite (2.3.1).
  - Rule 4: a 5.4 note in a `done` spec is allowed outside `Files`, and is listed.
  - Rule 8: no other spec text.
  - Rule 9 as 2.3.2.
  - Report: `Deviations` holds the rulings too, and a new `Notes:` line per step.
- Check: `grep -F "Notes:" .claude/agents/implementer.md` finds it; `grep -ciF "question" .claude/agents/implementer.md` prints `0`.

### 3.4 [ ] `implement` skill
- Files: `.claude/skills/implement/SKILL.md`
- Do:
  - Intro and Start: 2.3.1.
  - Limits 2: the note exception (2.4.2).
  - Limits 3, Steps 4–5 and Chunks 3: 2.3.3. A note in a `done` spec passes the per-step file check when its diff only adds lines.
  - Multi-agent 1: the test-writer reads cited items.
  - Review: `reviewer` and `code-reviewer` in one message, as 2.5. From round 2, both get the `--changed` output (2.5.3).
  - Finish 1: read the spec's Decisions only.
  - Finish 5: list the notes and rulings.
- Check: `grep -F "code-reviewer" .claude/skills/implement/SKILL.md` finds it; `grep -F "the items the spec cites" .claude/skills/implement/SKILL.md` finds nothing.

### 3.5 [ ] `reviewer` split into `reviewer` and `code-reviewer`; `session-review`
- Files: `.claude/agents/reviewer.md`, `.claude/agents/code-reviewer.md` (new), `.claude/skills/session-review/SKILL.md`
- Do:
  - `reviewer`: `model: sonnet`; the description and Method keep spec alignment only (2.5.1), and add 2.4.3. Remove Method 3 and the `correctness` kind.
  - `code-reviewer`: `model: opus`; moves in `reviewer`'s Limits, Method 3, the "only runs the code" part of Method 4, and the report format, as 2.5.1.
  - Both: the Input takes an optional changed-files list (2.5.3); with it, review those files and your findings of the last round, else the whole branch.
  - `session-review`: count both reviewers per round, and the implementer's rulings instead of the spec problems it raised.
- Check: `grep -cF "correctness" .claude/agents/reviewer.md` prints `0`; `grep -F "spec.md" .claude/agents/code-reviewer.md` finds only the line that forbids reading it; `grep -F "code-reviewer" .claude/skills/session-review/SKILL.md` finds it.

## 4. Done when

- **4.1** A fresh `reviewer` (requirements: §2 of this plan) and a fresh `code-reviewer` on this branch's diff have no blocking finding.
- **4.2** No file under `.claude/` or `docs/README.md` still tells the `implement` session or an `implementer` to read the whole spec, has the `implementer` ask a question, or forbids the 5.4 note.
- **4.3** The next feature run after the merge uses cited reads, `reviewer` and `code-reviewer`. Its `session-review` report compares review time and tokens per round with `B4-mcp`.

## 5. Open questions

- **5.1** *Settled (founder, 2026-12-13): `reviewer` on `sonnet`, `code-reviewer` on `opus`.*
- **5.2** *Settled (founder, 2026-12-13): both reviewers every round; from round 2 only the files `verify-plan.py --changed` lists (2.5.3).*
