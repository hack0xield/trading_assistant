# Agent workflow

Skills do the work, one agent judges it. The skill and agent files are the source of truth; this page shows only the flow and why it looks like this. Doc rules: `docs/README.md`.

## Flow per feature spec

| # | Step | Done by | Ends with |
|---|---|---|---|
| 1 | Plan | skill [plan-spec](../skills/plan-spec/SKILL.md), session A | a `draft` `spec.md` and its `plan.md`, listed in its `roadmap.md` §7 row |
| 2 | Spec check | `python3 .claude/hooks/check-spec.py <spec folder>` (run by `plan-spec`) | every requirement in scope is mapped |
| — | Gate 1 | founder says implement | the spec, the plan and their **[P]** items are accepted |
| 3 | Implement | skill [implement-spec](../skills/implement-spec/SKILL.md), new session B | every plan step `[x]` |
| 4 | Checks | `./check.sh` in the project (run by `implement-spec`) | all pass |
| 5 | Review | agent [reviewer](reviewer.md), fresh context (called by `implement-spec`) | nothing blocks; at most 2 rounds (`docs/README.md` 8.6) |
| 6 | `architecture.md` changes, result docs, `INSIGHTS.md`, plan deleted, spec `done` | `implement-spec`, session B or a new one | the report |
| — | Gate 2 | founder commits and merges | rejected findings (`[-]`) seen |
| 7 | Stage end (below) | founder and main session, after a stage's last spec | stage `done` |

- A code problem goes back to step 3. A spec problem, or a second round that still blocks, goes to the founder.
- Progress is on disk: step markers and Open findings in `plan.md`, changes in the working tree. A new session can continue after any step.
- **Stage end**: `python3 .claude/hooks/check-spec.py --stage <B1>` lists nothing, or the founder has accepted what it lists. The founder runs `./deploy.sh server`; the main session checks the stage's "Done when" on the server (`./status.sh server` and the checks it names), cleans up `INSIGHTS.md` with `engineering-insights`, and sets the stage to `done` in `docs/roadmap.md` §7 (`docs/README.md` 4.1).
- **Reopen**: when a `done` spec turns out broken, the main session sets it back to `in progress`, writes a new `plan.md` with the problem in its Open findings (`docs/README.md` 8.8), sets the stage back to `in progress` if it was `done`, and the flow goes to step 3. The 2-round count starts again.

## Who writes what

| Part | Type | Writes |
|---|---|---|
| `plan-spec` | skill | `spec.md`, `plan.md`, the spec's entry in `roadmap.md` §7 |
| `implement-spec` | skill | code, tests, the spec's status, the plan's markers and Open findings, the stage's status, `architecture.md` changes the spec decided, result docs, `INSIGHTS.md`; deletes the plan |
| `reviewer` | agent, `sonnet` (`opus` at stage end) | nothing; returns findings |
| `check-spec.py`, `check.sh` | scripts | nothing tracked |

## Rules for this folder

- An agent's limits come from its `tools` list and its prompt. Repo-wide limits are `permissions.deny` in `.claude/settings.json`; one `PreToolUse` hook asks for approval before any git write.
- Agents judge; they don't write and don't spawn agents. Wide reading and web research go to the built-in agents.
- Prompts don't restate CLAUDE.md, specs or skills. Subagents load CLAUDE.md themselves; skills are listed in `.claude/skills/README.md`.
- To add an agent or a skill for the flow, first show that an existing one can't do the job. Then add one row here.

## Why

- One writer at a time after gate 1; agents only judge. Handovers between writing agents lost the reasons behind decisions, and a subagent can't ask the founder (2026-12-01).
- A skill per stage, each in its own session, with the spec folder carrying the work between them. The planning conversation stays out of the implementing session.
- One read-only `reviewer` in a fresh context opens the source requirements itself, so a requirement the spec leaves out is still caught. Its Bash means read-only is not fully enforced; accepted.
- `tools` lists and `permissions.deny` instead of a regex guard hook: the first cycle with 7 agents and a guard needed 14 subagent runs for two items, and each guard fix opened a new bypass (2026-11-28).
- Scripts check what can be checked (`check-spec.py`, `check.sh`). The round limit and the fresh session stay rules in text until a script runs the flow.
- Revisit when real feature work shows a gap this setup can't cover.
