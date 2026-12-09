# Plan: the planner splits a plan into chunks, and implement runs each chunk in a fresh subagent

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when done; the result lives in the skills, `check-spec.py` and the docs in step 3.5.

- Branch: `tooling/implement-chunks` · Workflow: single-agent, main session
- Status: implemented; 4.1 passes (2026-12-09); 4.2 waits for the next spec planned after the merge, then delete this plan

## 1. Problem

- **1.1** Measured on the B1-strategy-sdk implement session, 2026-12-08/09: one session did all 8 steps itself, with about 470 tool calls. Its context reached about 368k tokens and was compacted twice. Every tool call resends the whole context, so later steps paid for all earlier ones.
- **1.2** Most of it was step work: edit scripts carrying whole old and new code blocks, many small reads, test output while iterating. `verify-plan.py` output was about 2k tokens a run.
- **1.3** Delegating every step to its own subagent would add a cold start per step and reread the same files, so the planner decides where a fresh subagent starts.
- **1.4** Goal: the main `implement` session stays at about 50–100k tokens for a whole spec, with no compaction.

## 2. Target behaviour

### 2.1 Plan format (founder, 2026-12-09)
- **2.1.1** The plan's header gets a `Chunks:` line that groups consecutive steps, for example `Chunks: 2.1–2.3 | 2.4–2.6 sonnet | 2.7–2.8`. Each chunk runs in one fresh subagent.
- **2.1.2** `Chunks: main` means the main session does every step itself. The planner writes it only when the whole plan is small (about 2 short steps), where a subagent is pure overhead.
- **2.1.3** A chunk may end with `sonnet` when its work is mechanical (renames, wiring, moving code). Without it, the subagent uses the main session's model.
- **2.1.4** Under `multi-agent`, the parallel waves stay as they are (`docs/README.md` 8.9, 8.10). `Chunks:` covers only the steps that run alone, and never a step in a wave of 2 or 3.
- **2.1.5** A plan without a `Chunks:` line, written before this change, runs as before: the main session does every step.

### 2.2 How the planner splits
- **2.2.1** A chunk is consecutive steps that read and change the same modules, so its agent reads them once. Start a new chunk where the next step needs a different set of files or skills.
- **2.2.2** Size: about 3 steps or 100k tokens of work at most. The 1.1 session averaged about 45k tokens and 60 tool calls per step.
- **2.2.3** A step likely to raise a question for the founder ends its chunk, so the answer doesn't restart much work.

### 2.3 How implement runs a chunk
- **2.3.1** The main session does Start, then, for each chunk with a step not `[x]`, records `git status --porcelain -uall` and starts a fresh `general-purpose` subagent with the chunk's model.
- **2.3.2** The subagent's input: the spec folder path, the chunk's step blocks from its first step not `[x]`, and the multi-agent prompt rules (`implement` Multi-agent 7) plus the habits in 2.4. It reads only what its steps need. For each step it writes the test first, then the code, lints its files and runs the step's `Check`.
- **2.3.3** It writes only its steps' `Files`. A file outside them that must change (for example, a test fixture broken by a new signature) is reported, not edited; the main session decides.
- **2.3.4** It stops at a question, a spec problem or a step failing 3 times. Its report covers each step it reached: changed files, the Check's summary line, deviations, questions, the files outside `Files` it needs changed, and `Findings for INSIGHTS: … | none`.
- **2.3.5** The main session checks per step that every changed file is in the step's `Files`, runs the step's `Check` itself and marks `[x]`. It records the insights at once, takes questions and spec problems to the founder, and starts a new subagent for the rest of the chunk after an answer.
- **2.3.6** Review fix rounds go to a fresh subagent the same way: the `[ ]` open findings and the `Files` of the steps they touch. The main session keeps Checks, Review and Finish.
- **2.3.7** Under `Chunks: main` or without a `Chunks:` line, the main session follows today's Steps section.

### 2.4 Working habits (founder, 2026-12-09)
Rules in `implement`, which acts on them (rule placement), also passed to every step and fix subagent:
- **2.4.1** Edit with the Edit tool and small unique anchors, not scripts that carry whole old and new blocks. Read long files by line range.
- **2.4.2** Batch independent reads and checks into one message. Skip low-value calls such as task tracking.
- **2.4.3** Iterate tests with `-q --tb=line` and read only the tail. The main session runs `verify-plan.py` in the background.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] The plan format
- Files: `docs/README.md` (8.9 changed, 8.11 new), `docs/specs/_template/plan.md` (header)
- Do: 8.9 says `single-agent` steps run one after another, in chunks (8.11). 8.11 states 2.1.1–2.1.5 and the split rules 2.2 in two lines, with a one-line why (1.1). The template header gets `· Chunks: <2.1–2.3> | <2.4–2.5> sonnet | main`.
- Check: `grep -F "Chunks:" docs/specs/_template/plan.md` and `grep -F "**8.11**" docs/README.md` find a line.

### 3.2 [x] `check-spec.py` checks the `Chunks:` line
- Files: `.claude/hooks/check-spec.py` (change)
- Do: when the header has `Chunks:`, it is `main`, or ranges of existing steps separated by `|`, each with an optional `sonnet`. The ranges are in plan order, don't overlap, and cover every step except those in a parallel wave (`check_parallel_steps`); a wave step in a chunk fails. No `Chunks:` line passes (2.1.5).
- Check: a sample spec folder in the scratchpad (a copy of a `done` spec set to `approved`, plus a plan) fails on a gap, an overlap, ranges out of order, an unknown step, a wave step in a chunk and an unknown model word, and passes on a good line, on `main` and with no line.

### 3.3 [x] The planner writes chunks
- Files: `.claude/skills/implementation-planner/SKILL.md` (change)
- Do: a `Chunks` section after Workflow with 2.1.2–2.1.4 and 2.2. Method 6 writes the `Chunks:` line. Conflict check item 9: the line follows that section. The Stop reply names the chunks.
- Check: `grep -F "Chunks:" .claude/skills/implementation-planner/SKILL.md` finds a line; `check-spec.py` passes on one existing spec folder (`docs/specs/backtester/B1-minimal-chart`).

### 3.4 [x] Implement runs chunks
- Files: `.claude/skills/implement/SKILL.md` (change)
- Do: a `Chunks` section before Multi-agent with 2.3.1–2.3.5 and 2.3.7, reusing Multi-agent 7 for the prompt rules rather than repeating them. Review 3 sends fixes to a subagent (2.3.6). The Multi-agent opening says steps that run alone go by Chunks. Limits get the habits 2.4, and Multi-agent 7 adds them to every subagent prompt.
- Check: `grep -F "Chunks:" .claude/skills/implement/SKILL.md` and `grep -F -- "--tb=line" .claude/skills/implement/SKILL.md` find a line.

### 3.5 [x] Flow docs
- Files: `.claude/agents/README.md` (flow row 4, Who writes what, Rules for this folder, a Why item with the 1.1 numbers), root `CLAUDE.md` (the "Subagents write nothing, except …" sentence), `.claude/skills/README.md` (the `implement` row, if its text no longer fits)
- Do: each says that chunk subagents write only their chunk's step files, citing `docs/README.md` 8.11. `CLAUDE.md` doesn't get longer than one clause.
- Check: `grep -rnF "8.11" CLAUDE.md .claude/agents/README.md` finds both.

## 4. Done when

- **4.1** Every step's Check passes, and `check-spec.py` passes on one existing spec folder.
- **4.2** The next spec planned after the merge has a `Chunks:` line that `check-spec.py` accepts. Its `implement` session's main context stays under about 100k tokens with no compaction, measured as in root `INSIGHTS.md` (`message.usage` in the session's `.jsonl`).

## 5. Later

- **5.1** `dev.sh` (`flow-setup/plan.md` 3.4.2) isn't built. When it is, it may start one session per chunk instead of one subagent.
- **5.2** Shared constraint with `verify-plan-skip-covered/plan.md`: both change `.claude/skills/implement/SKILL.md` and `.claude/agents/README.md`; whichever lands second adjusts its text.
