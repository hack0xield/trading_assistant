# Agent workflow

Skills do the work, two agents judge it. The skill and agent files are the source of truth; this page shows only the flow and why it looks like this. Doc rules: `docs/README.md`.

## Flow per feature spec

| # | Step | Done by | Ends with |
|---|---|---|---|
| 1 | Spec | skill [spec-creator](../skills/spec-creator/SKILL.md), session A | an interview with the founder, a `draft` `spec.md` in EARS with input provenance, listed in its `roadmap.md` §7 row |
| 2 | Spec check | `python3 .claude/hooks/check-spec.py <spec folder>` (run by `spec-creator`) | every requirement in scope is mapped; criteria in EARS; inputs tagged |
| — | Spec commit | founder says commit; the main session commits the spec on `docs/<folder>-spec` (`spec-creator` step 10) | the spec is committed; `implementation-planner` refuses an uncommitted one |
| — | Gate 0 | founder says plan it | the spec and its **[P]** items are accepted |
| 3 | Plan | skill [implementation-planner](../skills/implementation-planner/SKILL.md), session A or another | a requirements review and the founder's answers, the workflow (`single-agent`, or `multi-agent` when the founder accepts parallel steps), the `Chunks:` line, `plan.md`, an `approved` spec; `check-spec.py` passes |
| — | Gate 1 | founder says implement | the plan and its **[P]** items are accepted |
| 4 | Implement | skill [implement](../skills/implement/SKILL.md), new session B; each chunk of steps in a fresh [implementer](implementer.md) agent on Sonnet, or on Opus for chunks the plan marks `opus`, every fix round and an escalation on fixed triggers (`docs/README.md` 8.11). Each reads only the spec items its steps cite (8.12), rules where they leave a choice instead of asking (7.13), and adds the 5.4 note to a `done` spec item it makes untrue | every plan step `[x]`; rulings and notes reported |
| 5 | Checks | `python3 .claude/hooks/verify-plan.py <spec folder>` (run by `implement`): `./check.sh --full`, then the plan's other commands, once each; pytest commands `check.sh` covers are only collected, e2e runs only listed (`--full` ran the whole e2e suite), and a trailing `&& ./check.sh` in an older plan's step Check is dropped; a passing run is stored and reused while the tree and the commands stay the same | all pass |
| 6 | Review | agents [reviewer](reviewer.md) (spec alignment, runs `verify-plan.py`) and [code-reviewer](code-reviewer.md) (code), started side by side in fresh contexts by `implement`; from round 2 both get the `verify-plan.py --changed` list (`docs/README.md` 8.6) | nothing blocks; at most 4 rounds (8.6) |
| 7 | `architecture.md` changes, result docs, `INSIGHTS.md`, plan deleted, spec `done` | `implement`, session B or a new one | the report |
| — | Gate 2 | founder commits and merges | rejected findings (`[-]`) seen |
| 8 | Stage end (below) | founder and main session, after a stage's last spec | stage `done` |

- A code problem goes back to step 4. A spec problem (what review marks kind `spec`, `docs/README.md` 7.13; another mechanism or a ruling with every cited criterion met is a deviation, not one), or a fourth round that still blocks, goes to the founder; `spec-creator` changes the spec in a session other than the implementer's, `implementation-planner` updates the plan (an `[x]` step the change makes wrong becomes an `R0` open finding), then step 4 continues.
- Progress is on disk: step markers and Open findings in `plan.md`, changes in the working tree. A new session can continue after any step.
- **Stage end**: `python3 .claude/hooks/check-spec.py --stage <B1>` lists nothing, or the founder has accepted what it lists. The founder runs `./deploy.sh server`; the main session checks the stage's "Done when" on the server (`./status.sh server` and the checks it names), cleans up `INSIGHTS.md` with `engineering-insights`, and sets the stage to `done` in `docs/roadmap.md` §7 (`docs/README.md` 4.1).
- **Reopen**: when a `done` spec turns out broken, the main session sets it back to `in progress`, writes a new `plan.md` with the problem in its Open findings (`docs/README.md` 8.8), sets the stage back to `in progress` if it was `done`, and the flow goes to step 4. The 4-round count starts again.

## Who writes what

| Part | Type | Writes |
|---|---|---|
| `spec-creator` | skill | `spec.md`, the spec's entry in `roadmap.md` §7 |
| `implementation-planner` | skill | `plan.md`, the spec's `Status:` (`approved`); never the spec's content |
| `implement` | skill | code, tests, the spec's status, 5.4 notes in `done` specs, the plan's markers and Open findings, the stage's status, `architecture.md` changes the spec decided, result docs, `INSIGHTS.md`; deletes the plan. Its `implementer` agents write only their steps' files and 5.4 notes (`docs/README.md` 8.11) |
| `session-review` | skill, fresh session after a run | a report in `docs/specs/agent-workflow/review-<spec>/` and a row in its `baselines.md`; proposals only |
| `implementer` | agent, `sonnet` (`opus` for marked chunks, fix rounds and escalations, by `implement`) | its steps' `Files` and mechanical fallout, for a chunk, a fix round or a wave step |
| `reviewer` | agent, `sonnet` | nothing; returns findings on spec alignment |
| `code-reviewer` | agent, `opus` | nothing; returns findings on the code |
| `check-spec.py`, `verify-plan.py`, `check.sh` | scripts | nothing tracked; `verify-plan.py` keeps its last passing run in the git dir |

## Rules for this folder

- An agent's limits come from its `tools` list and its prompt. Repo-wide limits are `permissions.deny` in `.claude/settings.json`; one `PreToolUse` hook asks for approval before any git write.
- Agents judge; they don't write and don't spawn agents. Exceptions, all started by `implement`: one `implementer` agent per chunk of steps and per review fix round, writing only its steps' files and their mechanical fallout (`docs/README.md` 8.11); and under a `multi-agent` plan, for each wave of parallel steps, one built-in `general-purpose` test-writer for the wave and one `implementer` per step, each writing only its own files (5.4 notes it lists, and the session adds them), in parallel only when the plan's `After:` lines allow it (`docs/README.md` 8.9, 8.10). Wide reading and web research go to the built-in agents.
- Prompts don't restate CLAUDE.md, specs or skills. Subagents load CLAUDE.md themselves; skills are listed in `.claude/skills/README.md`.
- To add an agent or a skill for the flow, first show that an existing one can't do the job. Then add one row here.

## Why

- One writer at a time after gate 1; agents only judge. Handovers between writing agents lost the reasons behind decisions, and a subagent can't ask the founder (2026-12-01).
- A skill per stage, each in its own session, with the spec folder carrying the work between them. The planning conversation stays out of the implementing session.
- One read-only `reviewer` in a fresh context opens the source requirements itself, so a requirement the spec leaves out is still caught. Its Bash means read-only is not fully enforced; accepted.
- Spec anchoring (founder, 2026-12-13): plans cite needs and each worker reads only what its task cites, implementers rule instead of asking, the spec and the code are reviewed apart by `reviewer` (Sonnet) and `code-reviewer` (Opus) side by side, and `done` specs get a note when code changes what they pin (`docs/README.md` 5.4, 7.13, 8.6, 8.12). Why: builders read what their task cites (Kiro, Superpowers), a plan step is unambiguous, not complete, and workers make rulings, not stalls (Superpowers); spec compliance and code quality are reviewed apart with a hard verdict per criterion (Superpowers; Anthropic, harness design 2026); specs stay spec-anchored, not only spec-first (Böckeler, martinfowler.com 2025).
- `tools` lists and `permissions.deny` instead of a regex guard hook: the first cycle with 7 agents and a guard needed 14 subagent runs for two items, and each guard fix opened a new bypass (2026-11-28).
- Scripts check what can be checked (`check-spec.py`, `verify-plan.py`, `check.sh`). The round limit and the fresh session stay rules in text until a script runs the flow.
- Spec and plan are two skills with a gate between them: the founder settles what before how is written, and saying "plan it" is the approval, as "implement" is for the plan. The spec comes out of an interview in six categories, because each question the agent must ask is a hole an implementer would fill with a guess (2026-12-03).
- Only an open point about what the user or a contract sees is such a hole; how to build it is the planner's or the implementer's, and criteria pin observable results (`docs/README.md` 7.12, 7.13). Why: 54 commits changed spec text after approval over 24 backtester specs (about 2.25 per spec), and 7 of 12 sampled fixes only followed a mechanism or an internal detail, while each went to the founder and a `spec-creator` session (2026-12-12).
- EARS criteria and provenance tags are checked by `check-spec.py`, not left to the skill text: skill instructions can be ignored, a failing check can't (2026-12-03).
- Single-agent is the default and the planner picks it without asking; it asks only when the spec has parts worth building at the same time. Separate tests alone were not worth the question or the handovers (founder, 2026-12-04). There is one writer per file set: steps run in parallel only after an interface step, with no shared file (checked by `check-spec.py`), and the `implement` session keeps the plan, the questions to the founder and the checks. Parallel steps pay off when a spec has parts that meet only at an interface, such as a web UI and an API (2026-12-03).
- One `verify-plan.py` run replaces running each step `Check` and Verification line by hand, and skips step Checks that only rerun tests `check.sh` already ran: each check ran up to five times per step, and every run is a turn that re-sends the context (2026-12-04). Verification commands that only rerun those tests are skipped too: on B1-strategy-sdk one run took about 7 min, 220 s of it 21 Verification commands rerunning files `check.sh` had passed, and the script runs 2–5 times per feature (2026-12-09). A step `Check` never runs `./check.sh`: on B1-execution about 28 full-suite runs took 65 of 142 min (2026-12-09).
- Skills are split into project rules and references (`.claude/skills/README.md`), and a step names a reference only for its own subject: the B0.8 plan named every skill whose trigger matched, so four generic guides stayed loaded for the whole session (2026-12-04).
- `implement` runs steps in chunks, each in a fresh subagent, and the planner picks the chunks: on B1-strategy-sdk one session did all 8 steps in about 470 tool calls, reached about 368k tokens and was compacted twice, and every call resent the whole context (2026-12-09). A subagent per step would add a cold start and reread the same files, so a chunk is consecutive steps on the same modules. Goal: the main session stays at about 50–100k tokens per spec.
- `verify-plan.py` runs once before review round 1 and then only inside `reviewer`, once per round, and implementers run on Opus for fix rounds and for chunks with a step that fixes something broken, has a performance criterion or has heavy algorithmic work: on B2-run-viewer the main session and the reviewer ran it on the same tree in rounds 2–4 (about 28 min of repeats), and a Sonnet fix round with a speed target ran out of turns (founder, 2026-12-11).
- `verify-plan.py` reuses its last passing run when nothing it checks changed, and the reviewer starts it in the background and reads its output last: round 1 ran it twice on the same tree, and each round took about the run's time, 7.7–9.5 min against runs of 7.1–7.3 min, though reading didn't depend on it. The reviewer keeps its own run, so a fix round still ends with a full-tier run (review-round-time 1.1–1.6, 2026-12-12).
- After the last review round, `implement` reruns only `./check.sh` and the changed test files when only tests changed: the full rerun cost about 7 min for test-only fixes (B6-crowded-markers, 2026-12-12).
- Revisit when real feature work shows a gap this setup can't cover.
