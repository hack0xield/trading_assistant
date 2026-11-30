# Agent workflow

Skills do the work, one agent judges it. The skill and agent files are the source of truth; this page shows only the flow. Why the setup looks like this: [ADR-0008](../../docs/decisions/0008-skills-per-stage-read-only-reviewer.md).

## Flow per dev spec

| # | Step | Done by | Ends with |
|---|---|---|---|
| 1 | Plan | skill [plan-spec](../skills/plan-spec/SKILL.md), session A | a `draft` spec, listed in its `dev-plan.md` §7 row |
| 2 | Spec check | `python3 .claude/hooks/check-spec.py <spec>` (run by `plan-spec`) | every requirement in scope is mapped |
| — | Gate 1 | founder says implement | the spec and its **[P]** items are accepted |
| 3 | Implement | skill [implement-spec](../skills/implement-spec/SKILL.md), new session B | every step `[x]` |
| 4 | Checks | `./check.sh` in the project (run by `implement-spec`) | all pass |
| 5 | Review | agent [reviewer](reviewer.md), fresh context (called by `implement-spec`) | nothing blocks; at most 2 rounds (`docs/README.md` 7.7) |
| 6 | Result docs, `INSIGHTS.md`, spec `done` | `implement-spec`, session B or a new one | the report |
| — | Gate 2 | founder commits and merges | rejected findings (`[-]`) seen |
| 7 | Stage end (below) | founder and main session, after a stage's last spec | stage `done` |

- A code problem goes back to step 3. A spec problem, or a second round that still blocks, goes to the founder.
- Progress is on disk: step markers and Open findings in the spec, changes in the working tree. A new session can continue after any step.
- **Stage end**: `python3 .claude/hooks/check-spec.py --stage <B1>` lists nothing, or the founder has accepted what it lists. The founder runs `./deploy.sh server`; the main session checks the stage's "Done when" on the server (`./status.sh server` and the checks it names), cleans up `INSIGHTS.md` with `engineering-insights`, and sets the stage to `done` (`docs/README.md` 4.1).
- **Reopen**: when a `done` spec turns out broken, the main session sets it back to `in progress`, adds the problem to its Open findings, sets the stage back to `in progress` if it was `done`, and the flow goes to step 3. The 2-round count starts again.

## Who writes what

| Part | Type | Writes |
|---|---|---|
| `plan-spec` | skill | the dev spec, its entry in `dev-plan.md` §7 |
| `implement-spec` | skill | code, tests, the spec's status, markers and Open findings, the stage's status, result docs, `INSIGHTS.md` |
| `reviewer` | agent, `sonnet` (`opus` at stage end) | nothing; returns findings |
| `check-spec.py`, `check.sh` | scripts | nothing tracked |

## Rules for this folder

- An agent's limits come from its `tools` list and its prompt. Repo-wide limits are `permissions.deny` in `.claude/settings.json`; one `PreToolUse` hook asks for approval before any git write.
- Agents judge; they don't write and don't spawn agents. Wide reading and web research go to the built-in agents.
- Prompts don't restate CLAUDE.md, specs or skills. Subagents load CLAUDE.md themselves; skills are listed in `.claude/skills/README.md`.
- To add an agent or a skill for the flow, first show that an existing one can't do the job. Then add one row here.
