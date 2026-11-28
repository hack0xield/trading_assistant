# Project subagents

Subagents checked into this repo. Claude Code loads each agent's `description` at startup and uses it to decide when to delegate. The body loads only when the agent runs. This file is an overview and reference map. The agent files themselves are the source of truth.

## Workflow

```
task ─► planner ─► plan file (draft)
                        │  user reviews, sets status: accepted
                        ▼
                   implementer ─► code + tests (uncommitted) + implementation report
                        │
                        ▼
        architecture review · security review   (separate agents, not defined yet)
                        │
                        ▼
              user commits · ./deploy.sh server
```

- The main session is the orchestrator. It starts each agent, passes the artifacts on, and asks the user the questions that agents list. Agents do not spawn other agents.
- `researcher` can be called at any point for facts from the repo or the web.

## Agents

| Agent | Responsibility | Model | Tools | Writes | Input | Output |
|---|---|---|---|---|---|---|
| [researcher](researcher.md) | Answers questions from the repo or external sources with cited evidence | `sonnet` | Read, Grep, Glob, Bash, WebSearch, WebFetch | nothing | A question | A repository or external research report (findings, evidence, sources, not found) |
| [planner](planner.md) | Turns a task into one structured development plan that fits project rules and the implementer's skill map | `opus`, effort `high` | Read, Grep, Glob, Bash, Write, Edit | only its plan file, where CLAUDE.md puts dev specs | A task or stage item | Plan file (status `draft`) and a short summary: blocking questions, assumptions |
| [implementer](implementer.md) | Carries out an accepted plan across backend and frontend, runs the tests and checks, and verifies its own changes | `sonnet` | Read, Edit, Write, Grep, Glob, Bash, Skill | code, tests, `.env.example`, `INSIGHTS.md`, the plan's status and step markers | Plan path (status `accepted` or `in progress`) | Uncommitted changes and an implementation report (steps, files, command evidence, deviations, items for reviewers) |

### researcher

- **Permissions:** no Write or Edit. Read-only Bash, read-only `curl`, no secrets, and no skills or subagents. These rules are set in the prompt only; `tools` enforces the lack of Write, Edit, Skill and Agent.
- **Artifacts:** the report comes back as its final message. It saves no files.

### planner

- **Permissions:** the guard hook allows Write and Edit only on `docs/dev/[A-Z][0-9]*.md`. Bash is limited to read-only commands (a best-effort hook plus the prompt). It cannot read `deploy/targets/*.env`. It has no Skill or Agent tool.
- **Skills:** none preloaded and no Skill tool. It reads the implementer's **Skill map**, **Scope of work** and **Verification** sections, then the `SKILL.md` files that the map lists for the task, so each step names only skills and checks the implementer will use.
- **Reads:**
  - the specs CLAUDE.md points to: the stage and its acceptance criteria, business requirements, and existing dev specs. It also searches `docs/` for others; no spec file is named in its prompt;
  - root and project `CLAUDE.md`, project `README.md`, project and root `INSIGHTS.md`, code and project config.
- **Plan format:** Status · Stage · Branch, then Scope, Constraints (each with its source), Steps (Files, Area, Skills, Do, Check, Depends on), Acceptance criteria, Verification, Open questions, Later.
- **Conflict check:** before it writes, the planner checks each step against the rules in CLAUDE.md, the specs, the project skills and INSIGHTS.md. Each step also needs a skill from the map, a pass/fail check, minimal-first scope, and no work outside the implementer's scope. The prompt names no design rules itself.

### implementer

- **Permissions:** the guard hook blocks:
  - writes to `promt.txt`, `data/`, `runs/`, `reports/`, `deploy/targets/*.env`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/agents/`, `docs/business/`, `docs/decisions/`, `docs/README.md`, `docs/dev/dev-plan.md`, `docs/dev/backtester-plan.md` and `docs/dev/agents-plan.md`;
  - `deploy.sh` and `stop.sh` on any target except `local`;
  - `git push`, `clean`, `rebase`, `merge` and `reset --hard`.

  `git commit` still needs approval through the repo hook in `.claude/settings.json`.
- **Skills:** preloads only `engineering-insights`. It loads the others with the Skill tool, from the step's `Skills` field or the triggers in its **Skill map**. That map is the one place in the agent suite that names project skills.
- **Scope:** backend (everything except UI) and frontend (any UI a project serves). Rules for each area come from CLAUDE.md, the specs, the skills and INSIGHTS.md, not from the prompt.
- **Verification:** the lint and format commands from the project's CLAUDE.md, other configured static checks, the full test suite, the plan's checks, UI checks, acceptance criteria and a scope check of its own diff. It does not review architecture or security, deploy beyond the local target, or commit.

## Plan file contract

| Field | Set by | Values |
|---|---|---|
| `Status:` | planner → `draft`; user (via main session) → `accepted`; implementer → `in progress`; user → `done` after the server deploy (CLAUDE.md: a stage is done only when it runs on the server) | draft · accepted · in progress · done |
| Step markers | implementer only | `[ ]` to do · `[x]` passed its check · `[!]` blocked |
| Everything else | planner only; the implementer reports deviations instead of editing | — |

## Guard hook

`.claude/hooks/agent-guard.sh <role>` runs as a `PreToolUse` hook declared in each agent's frontmatter. It runs on `Read|Write|Edit|Bash` and exits 2 to block a call. It is a deterministic net under the prompt rules. Its Bash checks match patterns and are not a sandbox.

## Rule sources: planner and implementer

| Rule | Agent | Source |
|---|---|---|
| Single responsibility; distinct, trigger-style descriptions | both | [S1] best-practice tips |
| Tool allowlists, plus `PreToolUse` hooks for limits that must hold | both | [S1] `tools`, `hooks`, the db-reader example; [S2] "enforce the rules that can't have exceptions" |
| CLAUDE.md is not repeated in agent bodies; subagents inherit it | both | [S1] CLAUDE.md inheritance |
| Only process skills are preloaded; design skills load on demand (Skill tool for the implementer, reading `SKILL.md` for the planner), since subagents don't inherit the parent's skills | both | [S1] `skills` field |
| No `Agent` tool: the main session orchestrates | both | [S1] nesting needs `Agent` in `tools`; [S8] orchestrator-workers; [S2] delegating the same task doesn't improve the answer |
| Opus with high effort for planning, Sonnet for implementation | both | [S3] `opusplan`; [S2] model choice; [S1] `model`, `effort` |
| Plan as a file with a written definition of done, built in a fresh context | both | [S2] SPEC.md and fresh session; [S10] feature list and progress file |
| Each step has a pass/fail `Check` | both | [S2] "give it a check to run"; [S8] ground truth from the environment |
| Only the implementer changes step markers, and only after a check passes | both | [S10] "only by changing the status of a passes field", "after careful testing" |
| One step at a time, in dependency order | both | [S10] incremental work |
| Report evidence as the command and its output, not "tests pass" | implementer | [S2] ask for evidence |
| No self-review of architecture or security; a fresh reviewer does it | implementer | [S2] a fresh reviewer "hasn't seen your reasoning"; [S8] evaluator-optimizer |
| No `isolation: worktree`, because the worktree branches from the default branch, not the feature branch | implementer | [S1] `isolation` |
| No `memory:` on the planner, because it auto-enables Write and Edit | planner | [S1] `memory` |
| Assumptions become **[P]** items and questions are listed, because a subagent can't ask the user | planner | [S1] only the final message returns **[Inference]** |
| Plans fit the implementer's skill map and verification rules | planner | Founder's brief for this suite; `implementer.md` is the single source |
| Spec style, where specs and plans live | planner | `CLAUDE.md` Rules, "Where things live" and "Read when" |
| Specs are found through CLAUDE.md, not hard-coded paths, so a docs layout change needs one edit | both | Founder's decision (2026-11-28) |
| Architecture, design, testing, safety and product rules are not written in the prompts; the agents read them from CLAUDE.md, the specs, the skills and INSIGHTS.md, so changing a rule needs no agent edit | both | Founder's decision (2026-11-28); [S1] CLAUDE.md inheritance |
| Read INSIGHTS.md before work; record insights at the end | both | `CLAUDE.md` "Read when"; `.claude/skills/engineering-insights/SKILL.md` |
| Minimal first version; extras go to "Later" | planner | Founder feedback (2026-11-25) |
| Constraints and acceptance criteria cite stable item IDs; decisions that need an ADR are proposed under "Open questions", since the planner can't write ADRs | planner | `docs/README.md` §2, §5 |

### Sources

All fetched 2026-11-28. Docs pages are living documents with no page date.

| ID | Source |
|---|---|
| S1 | Create custom subagents: https://code.claude.com/docs/en/sub-agents |
| S2 | Best practices for Claude Code: https://code.claude.com/docs/en/best-practices |
| S3 | Model configuration: https://code.claude.com/docs/en/model-config |
| S4 | Skill authoring best practices: https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices |
| S5 | Agent Skills specification: https://agentskills.io/specification |
| S6 | Extend Claude with skills: https://code.claude.com/docs/en/skills |
| S7 | Common workflows (plan before editing): https://code.claude.com/docs/en/common-workflows |
| S8 | Building effective agents (2024-12-19): https://www.anthropic.com/engineering/building-effective-agents |
| S10 | Effective harnesses for long-running agents (2025-11-26): https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents |

S4–S7 shaped the skill-related rules: skills are named by their `name`, descriptions act as triggers, and bodies load on demand. Edit project skills according to them.

## Known gaps

- The `researcher` limit to read-only Bash is set in its prompt only. It has no guard hook.
- There is no `Stop` hook that forces the tests and lint to run before the implementer finishes. Add one once a project has its test and lint config [S2].
- `.claude/settings.json` has no `deny` rules for `deploy/targets/*.env`. The guard covers only the planner and implementer, and does not cover Grep.
- The architecture and security reviewer agents are not defined yet. Until they are, use `/code-review` and `/security-review`.

## Changing an agent

- Edit the agent file, then update this README's table and its source rows.
- Change implementer skills only in its **Skill map**, because the planner reads that section.
- If the docs layout changes, update CLAUDE.md ("Where things live", "Read when") and the path patterns in `.claude/hooks/agent-guard.sh`: the planner's plan-file pattern and the implementer's protected specs. The agent prompts name no spec files.
- Changes to the guard hook need a manual allow/block run on sample hook JSON. The hook blocks the implementer from editing itself.
