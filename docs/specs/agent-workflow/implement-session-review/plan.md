# Plan: fewer full-suite runs and cheaper chunks in implement

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when done, together with `report.md` (the B1-execution session review it acts on). The result lives in the skills, agents, scripts and docs named in the steps.

- Branch: `tooling/implement-session-review` · Workflow: single-agent, main session
- Status: in progress

## 1. Problem

All numbers are from the B1-execution implement session, 2026-12-09 (`report.md` and its transcripts); costs are API-price equivalents.

- **1.1** It took 142 min. About 65 min went to waiting for `./check.sh` (165 s, 1,706 tests, serial), which ran about 28 times.
- **1.2** Each run came from a step `Check` ending in `&& ./check.sh`: the chunk subagent ran it, the main session re-ran it, `verify-plan.py` ran it once for every distinct step Check (7 × 2.75 min), and the reviewer ran `verify-plan.py` again. Nothing in the planner skill or `docs/README.md` asks for that suffix; the planner added it on its own.
- **1.3** Subagents started `check.sh` with Monitor or in the background, then reported before it finished. One stayed alive 38 min for 10 min of work, and its leftover run slowed the main session's `verify-plan.py`.
- **1.4** Two chunks ended with `check.sh` failing in files outside their `Files` (imports of a removed module, fixtures broken by new param defaults). The subagent may not edit them, so each cost a report, a fix in the main session and another full run.
- **1.5** The property tests were the last step, so they found the AC-55 spec conflict only after the rest was built: the founder was blocked 12 min, and the redo took 18 min and about 6 M tokens.
- **1.6** Turns that ran, polled or waited for checks used 14 M of the 45 M cache read (31 %).
- **1.7** Chunk 3 (two large steps, 22 files) ran 86 turns at about 196k context each: 28 % of the session's cost. Cost grows with turns × context, so one long chunk costs far more than two short ones.
- **1.8** A chunk costs about 1 M tokens just to exist: 0.3–0.5 M of cold start (the subagent starts at about 33k context and reads for 6–18 turns before its first edit), plus 0.5–0.9 M of main-session turns to start and verify it. A small step merged into a neighbouring chunk adds about 0.7 M, so a chunk of one small step costs more than it saves.
- **1.9** Session cost $23.11: main session $5.32 (23 %), six chunk agents on Opus $17.03 (74 %), reviewer on Sonnet $0.74 (3 %). Sonnet 5.5 costs half of Opus 5.5 in every category (input, cache read, cache write, output).

## 2. Target behaviour

- **2.1** A step's `Check` runs only that step's own tests and lint, never `./check.sh`. `check-spec.py` fails a plan whose step Check contains `check.sh`, so the planner can't slip it back in.
- **2.2** Who runs the full suite: each chunk subagent once, at the end of its chunk; `verify-plan.py` once per run. The main session re-runs only each step's own `Check` (seconds) before marking `[x]`.
- **2.3** `verify-plan.py` strips a trailing `&& ./check.sh` from a step Check in older plans, since it has just run `check.sh`; the rest is then covered or run as today.
- **2.4** Subagents run checks in the foreground: no Monitor and no background runs, and every background job is stopped before reporting.
- **2.5** Mechanical fallout: a chunk subagent may change a file outside its steps' `Files` when the change only follows a removed, moved or renamed symbol, or a changed signature or default (imports, call sites, fixture arguments). It lists each such file in its report. It never changes an assertion, an expected value or a test's selection there; it reports that instead, as today. Parallel implementers (waves) keep reporting, since parallel steps must not share files. The reviewer treats such a file as in scope when its diff is only that kind of change.
- **2.6** Risk-first order: the planner puts invariant, property and golden tests in the step right after the core they test, not at the end, so a spec conflict shows up before later steps build on that core.
- **2.7** Chunk size, bounded on both sides:
  - At least: no chunk of a single small step (about 3 files or fewer); it joins the neighbouring chunk it shares the most files with (1.8).
  - At most: one large step, or about 12 files. Split only at an interface boundary, where the earlier step's `Do:` fixes the names, signatures and shapes the next one builds on; a step that can't be split cleanly stays whole (1.7).
  - Each chunk subagent may read the whole plan (Constraints and every step's `Do:`) to see the full scope; what it carries in context is the code of its own steps. An 8-step plan usually gets 3–4 chunks.
- **2.8** Workers run as a custom `implementer` agent (`.claude/agents/implementer.md`), not `general-purpose`:
  - `model: sonnet` by default (1.9).
  - `tools: Read, Edit, Write, Bash, Grep, Glob, Skill`: no Monitor, task, Agent, web or MCP tools.
  - `maxTurns: 60`, about 1.5× a normal chunk (21–44 turns; chunk 3 took 86), so a struggling chunk returns partial work instead of running on.
  - Its own instructions hold the worker rules (today's Multi-agent 7, fallout 2.5, foreground 2.4, the report format), so the main session sends only the spec folder and the step blocks.
  - It runs chunks, fix rounds and wave implementers. The wave test-writer stays `general-purpose`.
- **2.9** Every chunk runs on Sonnet; the plan names no model. The planner doesn't predict which steps need Opus, since it would mark every sizeable step and defeat the purpose. `sonnet` in older plans' `Chunks:` line is accepted and ignored.
- **2.10** Escalation, decided by the main session on fixed triggers only:
  - Triggers: the implementer hits `maxTurns` (the main one: a weaker model shows as more turns, not as failure; no step in the 6 implement sessions so far was ever marked `[!]`); a step fails 3 times; a step `Check` or the end-of-chunk `check.sh` that the implementer reported as passing fails when the main session runs it.
  - Not triggers: a question or a spec problem (to the founder; the chunk then continues on Sonnet); code that looks weak (the reviewer's job).
  - Action: a new `implementer` with `model: opus` (the Agent tool's `model` overrides the definition) for the chunk's steps not `[x]`, with the failure output. That chunk only, at most once; if Opus fails too, the step is `[!]` and goes to the founder.
  - The main session lists each escalation (chunk, trigger) in its final report.
- **2.11** The reviewer runs on Opus for every spec: the stronger model checks the cheaper model's work, for less than $1.50 more per spec.
- **2.12** Expected on a spec like B1-execution: about 8 full-suite runs instead of 28 (about 22 min of test waiting instead of 65), about 30 % fewer tokens, and about $12 instead of $23.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] `verify-plan.py` strips `&& ./check.sh` from step Checks
- Files: `.claude/hooks/verify-plan.py` (change)
- Do: in `collect`, a step Check ending in `&& ./check.sh` (any spacing) keeps only the part before it; a Check that is only `./check.sh` folds into the `check.sh` line. Say so in one sentence of the module docstring.
- Check: the sample plan in 4.1 gives the expected lines.

### 3.2 [x] `check-spec.py`: no `check.sh` in step Checks
- Files: `.claude/hooks/check-spec.py` (change)
- Do:
  - For each `- Check:` line under the plan's Steps that contains `check.sh`, report `plan.md: step <n>: Check runs check.sh; a step Check runs only its own tests (docs/README.md 8.3)`. Add 8.3 to the module docstring's list.
  - `check_chunks` keeps accepting `sonnet` (older plans) and rejects any other model.
- Check: the sample plan in 4.2 fails with the step line; without the suffix it passes.

### 3.3 [x] The `implementer` agent
- Files: `.claude/agents/implementer.md` (new)
- Do: frontmatter by 2.8 (`name`, `description`, `tools`, `model: sonnet`, `maxTurns: 60`). Body: input (spec folder, step blocks), the rules moved from implement Multi-agent 7, the chunk rules (write the steps' `Files`, mechanical fallout 2.5, foreground checks 2.4, `./check.sh` once after the last step's Check), stop at a question, a spec problem or a step failing 3 times, and the report format (per step: changed files, Check summary line, deviations, questions, fallout files, files outside `Files` it needs changed; then the `check.sh` summary line and `Findings for INSIGHTS: … | none`). Under 60 lines, like `reviewer.md`.
- Check: `grep -F "model: sonnet" .claude/agents/implementer.md` and `grep -F "foreground" .claude/agents/implementer.md` find lines.

### 3.4 [x] Implement skill: workers are `implementer`
- Files: `.claude/skills/implement/SKILL.md`
- Do:
  - Chunks 1–4: start the `implementer` agent with no model (2.9); its input is the spec folder and the chunk's step blocks; the rules and report format are the agent's, so drop them here.
  - New Chunks item: escalation by 2.10. Finish 5: the report lists escalations.
  - Chunks 5: every changed file is in the step's `Files` or on the fallout list with a mechanical diff; run each step's own `Check`, not `check.sh`.
  - Multi-agent 3 and 7: implementers are `implementer` agents; 7 keeps only what the test-writer needs, since the implementer's rules moved to the agent.
  - Review 1: drop "Use `model: opus` for the last spec of a stage". Review 3: the fix round runs on `implementer`.
- Check: `grep -cF "general-purpose" .claude/skills/implement/SKILL.md` prints 1 (the test-writer); `grep -F "implementer" .claude/skills/implement/SKILL.md` finds Chunks 1.

### 3.5 [x] Planner skill: Checks, order, chunk size, no model marker
- Files: `.claude/skills/implementation-planner/SKILL.md`
- Do:
  - Write the plan, step 6: "every step leaves the tests passing" becomes "every step leaves its own tests passing; the whole suite passes at the end of each chunk". Add risk-first order (2.6).
  - Conflict check 3: a step's `Check` runs only its own tests and lint, never `./check.sh` (2.1, 2.2), with 1.1 as the Why.
  - Chunks: replace "At most about 3 steps or 100k tokens" with 2.7, with 1.7 and 1.8 as the Why. Drop the `sonnet` rule: chunks name no model (2.9). Conflict check 9 follows.
- Check: `grep -F "check.sh" .claude/skills/implementation-planner/SKILL.md` shows only the "never" rule and the wave rule; `grep -F "12 files" .claude/skills/implementation-planner/SKILL.md` finds a line; `grep -cF "sonnet" .claude/skills/implementation-planner/SKILL.md` prints 0.

### 3.6 [x] `docs/README.md` 8.3 and 8.11
- Files: `docs/README.md`
- Do:
  - 8.3: a step's `Check` runs only that step's own tests and lint, never `./check.sh`, which each chunk subagent runs once at the end of its chunk and `verify-plan.py` once; `check-spec.py` checks it. Why: 1.1 in one clause.
  - 8.11: each chunk runs in the `implementer` agent on Sonnet, and the line names no model (`sonnet` in older plans is ignored); the main session escalates to Opus by the implement skill's rule. The example becomes `Chunks: 2.1–2.3 | 2.4–2.5 | 2.6–2.8`. Why: 1.9 in one clause.
- Check: `grep -F "never \`./check.sh\`" docs/README.md` finds 8.3; `grep -F "implementer" docs/README.md` finds 8.11.

### 3.7 [x] Reviewer on Opus, scope rule, flow docs
- Files: `.claude/agents/reviewer.md` (frontmatter and item 5), `.claude/agents/README.md` (the agents table, row 5 and the Why item on `verify-plan.py`), `docs/specs/agent-workflow/verify-plan-skip-covered/plan.md` (5.2)
- Do:
  - `reviewer.md`: `model: opus` (2.11). Item 5: a file outside `Files` whose diff only follows a removed, moved or renamed symbol or a changed signature or default is expected; one that changes an assertion, expected value or test selection is `scope`.
  - agents README: reviewer row says `opus`; add an `implementer` row (agent, `sonnet`, `opus` on escalation; writes its steps' files); extend the Why item with 1.1 in one clause.
  - Mark verify-plan-skip-covered 5.2 (xdist) *Dropped*, with the reason in 5.1 below.
- Check: `grep -F "model: opus" .claude/agents/reviewer.md` and `grep -F "renamed symbol" .claude/agents/reviewer.md` find lines; `grep -F "implementer" .claude/agents/README.md` finds the row.

## 4. Done when

- **4.1** A sample plan with `Project: backtester` in the scratchpad, run with `python3 .claude/hooks/verify-plan.py <folder>`, runs `./check.sh` once and prints `ok … (ran in check.sh)` for the step Check `uv run pytest -q -x --tb=short tests/test_broker.py && ./check.sh`, labelled with the stripped command.
- **4.2** `python3 .claude/hooks/check-spec.py <sample folder>` on a sample spec and plan with that step Check prints the 3.2 line and exits 1; the same plan without the suffix passes, and with `Chunks: 2.1–2.2 | 2.3 opus` fails on the model.
- **4.3** `python3 .claude/hooks/check-spec.py` passes on every spec folder that has a `plan.md` on `main`.
- **4.4** A smoke test: the main session starts `implementer` with a one-line task (`git -C <repo> branch --show-current` and report); its transcript shows `claude-sonnet-5-5`, and its first-turn context is recorded against the 33k of `general-purpose`.
- **4.5** On the next spec implemented after the merge, measured from its transcripts against B1-execution (per criterion where it applies):
  - `check.sh` runs at most about 10 times, and no subagent is alive after its report;
  - no chunk averages more than about 120k context per turn;
  - cost per criterion about half of B1-execution's ($23.11 / 61 = $0.38);
  - no more blocking review findings or fix rounds than B1-execution had;
  - escalations are listed with their triggers. If Sonnet keeps struggling on one kind of step, a narrow model marker for that kind becomes a new proposal.
  - Then delete this plan and `report.md`.

## 5. Rejected

- **5.1** `pytest-xdist -n auto` in `check.sh`: measured 165 s → 30 s on 12 cores, about 4.5 GB peak, all tests passing twice. The founder rejected it: every core busy for 30 s slows the machine more than 165 s on one core, and the run would depend on the machine's core count.
- **5.2** The reviewer reusing `verify-plan.py` output through a working-tree hash: once 2.1 and 2.2 hold, a run costs about 3–4 min, so the cache would add a mechanism with no gap to fill.
- **5.3** The planner searching for callers and pinned expectations: mechanical fallout (2.5) removes most of the cost it targeted, and the rest (a changed expected value) is rare and stays a report.
- **5.4** The git hook denying git writes from subagents: tested three times on 2026-12-09; the hook's "ask" reached the founder each time (5–19 s wait), and the prompt shows that a subagent is asking. The `git rm --cached` in `217f9cc` was a one-off approval.
- **5.5** A planner `opus` marker for design-heavy chunks: the planner would mark every sizeable step (chunk 3 would have been one) and defeat the cost cut. Escalation on fixed triggers (2.10) replaces it.
- **5.6** Lower `effort` for the `implementer`: deferred until one spec has run on Sonnet, so a quality change has a single cause.
