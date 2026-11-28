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
                   test-writer ─► coverage report + gap tests
                        │  failing new tests go back to the implementer, which fixes the code
                        ▼
                   implementer (fixes)
                        │
                        ▼
                   plan-verifier ─► verdict per step, criterion and requirement
                        │
                        ▼
                   architecture-reviewer ─► findings or "No findings"
                        │
                        ▼
                   doc-writer ─► docs and diagrams
                        │
                        ▼
              user commits · ./deploy.sh server
```

- The main session is the orchestrator. It starts each agent, passes the artifacts on, and asks the user the questions that agents list. Agents do not spawn other agents.
- A FAIL from the plan-verifier or a blocking finding goes back to the implementer (fix) or to the planner (re-plan).
- The test-writer also runs on demand for existing code or UI. `researcher` can be called at any point for facts from the repo or the web.
- Security review stays with `/security-review` until a security reviewer agent exists.
- Reviewers and writers report insights; only the implementer and the main session write `INSIGHTS.md`.

## Agents

| Agent | Responsibility | Model | Tools | Writes | Input | Output |
|---|---|---|---|---|---|---|
| [researcher](researcher.md) | Answers questions from the repo or external sources with cited evidence | `sonnet` | Read, Grep, Glob, Bash, WebSearch, WebFetch | nothing | A question | A repository or external research report (findings, evidence, sources, not found) |
| [planner](planner.md) | Turns a task into one structured development plan that fits project rules and the implementer's skill map | `opus`, effort `high` | Read, Grep, Glob, Bash, Write, Edit | only its plan file, where CLAUDE.md puts dev specs | A task or stage item | Plan file (status `draft`) and a short summary: blocking questions, assumptions |
| [implementer](implementer.md) | Carries out an accepted plan across backend and frontend, writes the logic and its tests, runs the tests and checks, and verifies its own changes | `sonnet` | Read, Edit, Write, Grep, Glob, Bash, Skill | code and tests, `.env.example`, `INSIGHTS.md`, the plan's status and step markers | Plan path (status `accepted` or `in progress`) | Uncommitted changes and an implementation report (steps, files, command evidence, deviations, items for reviewers) |
| [test-writer](test-writer.md) | Checks that a finished plan's criteria, cited requirements and risky branches are covered by tests, and adds tests for real gaps only | `sonnet` | Read, Grep, Glob, Bash, Write, Edit, Skill | only test files under `<project>/tests/` | Accepted plan, cited specs and IDs, implementer diff, existing tests; or a code area or UI on demand | Gap tests plus a coverage report (item → tests → covered/added/gap, failing tests as possible bugs, command evidence) |
| [plan-verifier](plan-verifier.md) | Checks a finished implementation against every step, acceptance criterion and cited requirement of its plan | `sonnet` | Read, Grep, Glob, Bash | nothing | Plan path, optionally the implementer report | Verdict tables (PASS, PARTIAL, FAIL, NOT VERIFIABLE) with evidence, commands run and not run, scope check |
| [architecture-reviewer](architecture-reviewer.md) | Reviews architectural boundaries of a change against the repo's rules | `opus`, effort `high` | Read, Grep, Glob, Bash | nothing | A base ref, `uncommitted` or paths; optionally a plan | Findings (severity, rule ID, `file:line`, evidence), unverified list, checked list, or "No findings" |
| [doc-writer](doc-writer.md) | Documents what was built and turns plans, ADRs and reports into docs with Mermaid diagrams, placed per the docs layout | `sonnet` | Read, Grep, Glob, Bash, Write, Edit | only the doc paths the docs layout assigns to it | A source (plan, code area, ADR, report) and a doc kind | Docs plus a report (written, diagrams, possibly stale, proposals for founder-owned docs, questions) |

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
  - writes to `promt.txt`, `data/`, `runs/`, `reports/`, `deploy/targets/*.env`, `.claude/settings*.json`, `.claude/hooks/`, `.claude/agents/`, `docs/business/`, `docs/decisions/`, `docs/README.md`, `docs/dev/dev-plan.md`, `docs/dev/backtester-plan.md`, `docs/dev/agents-plan.md`, and the doc-writer's `docs/dev/architecture.md` and `docs/guides/`;
  - `deploy.sh` and `stop.sh` on any target except `local`;
  - `git push`, `clean`, `rebase`, `merge` and `reset --hard`.

  `git commit` still needs approval through the repo hook in `.claude/settings.json`.
- **Skills:** preloads only `engineering-insights`. It loads the others with the Skill tool, from the step's `Skills` field or the triggers in its **Skill map**. That map is the one place in the agent suite that names project skills.
- **Scope:** backend (everything except UI) and frontend (any UI a project serves). Rules for each area come from CLAUDE.md, the specs, the skills and INSIGHTS.md, not from the prompt.
- **Tests:** it writes the tests for its own logic (Method 3.2). After it finishes, the test-writer may add tests. It fixes the code that failing test-writer tests expose and never weakens, skips or deletes them (hard limit 6).
- **Verification:** the lint and format commands from the project's CLAUDE.md, other configured static checks, the full test suite, the plan's checks, UI checks, acceptance criteria and a scope check of its own diff. It does not review architecture or security, deploy beyond the local target, or commit.

### test-writer

- **Permissions:** the guard hook allows Write and Edit only under `backtester/tests/` and `agents/tests/`. Bash may run tests, but not deploy or stop scripts, git writes, or `uv add/remove/lock/pip/init`. Writes made through Bash itself are not guarded (see Known gaps).
- **Skills:** none preloaded. It reads the implementer's **Skill map** and loads every skill whose trigger fits the tests, with the Skill tool.
- **Reads:** the plan, the specs and requirement IDs it cites, the implementer's diff, the existing tests, CLAUDE.md and INSIGHTS.md.
- **Rules:** expected values come from the spec, the plan or a shown hand calculation, never from the code's output. It never edits production code or the implementer's tests. A new test that fails stays failing and is reported as a possible bug.
- **Output:** the coverage table (item → tests → covered / added / gap), tests added, failing tests, problems in the implementer's tests, snapshots changed, needs, command evidence.

### plan-verifier

- **Permissions:** no Write or Edit. Bash is read-only, plus check-only runs: `uv run [--locked|--frozen]` with `pytest`, `ruff check`, `ruff format --check|--diff`, `lint-imports` or `ty check`. `--fix`, `--unsafe-fixes` and snapshot-update flags are blocked anywhere in the command.
- **Skills:** none.
- **Reads:** the plan, the specs and requirements it cites (found through CLAUDE.md), the files each step names, git status and diff.
- **Rules:** one row per step, criterion and cited ID. Missing evidence is never PASS. The implementer's report and `[x]` markers are claims, not evidence. No recommendations outside the plan's items.
- **Output:** verdict counts, steps, criteria and requirements tables, commands run and not run, and extra or missing files.

### architecture-reviewer

- **Permissions:** no Write or Edit. Bash is read-only, plus `uv run [--locked|--frozen] lint-imports`.
- **Skills:** no Skill tool. It reads the `SKILL.md` of each architecture or design skill that the implementer's **Skill map** lists for the code under review.
- **Reads:** the diff in scope, CLAUDE.md (root and project), accepted ADRs, specs, INSIGHTS.md.
- **Rules:** deterministic evidence first (`lint-imports`, else import lines). Each finding carries a severity (`blocking` or `non-blocking`), a rule ID, `file:line` and an exact quote or command output. Uncertain findings go to "Unverified". Style, linter issues, untouched pre-existing issues and speculation are excluded. No fix proposals.
- **Output:** findings, unverified and checked tables, or `No findings. Checked: …`.

### doc-writer

- **Permissions:** the guard hook allows Write and Edit only on `docs/dev/architecture.md`, `docs/guides/<slug>.md` and `backtester/README.md` or `agents/README.md` (ADR-0006). Bash is read-only.
- **Skills:** none.
- **Reads:** the docs layout and flow in the docs conventions that CLAUDE.md points to, the source material, the specs and ADRs it cites, the code, the glossary.
- **Rules:** documents only what exists and cites IDs instead of copying requirements. One Diátaxis kind per doc. C4 context and container diagrams in Mermaid, each with its source named below it. Changes to specs, ADRs, the glossary and stage status are only proposed.
- **Output:** docs written, diagrams, possibly stale docs, proposals for founder-owned docs, assumptions, questions.

## Plan file contract

| Field | Set by | Values |
|---|---|---|
| `Status:` | planner → `draft`; user (via main session) → `accepted`; implementer → `in progress`; user → `done` after the server deploy (CLAUDE.md: a stage is done only when it runs on the server). For tooling items with no deploy (e.g. `T1`), the executor sets `done` when all acceptance criteria pass, not on merge or deploy (founder decision 2026-11-28) | draft · accepted · in progress · done |
| Step markers | implementer only | `[ ]` to do · `[x]` passed its check · `[!]` blocked |
| Everything else | planner only; the implementer reports deviations instead of editing | — |

- Reviewers and writers never edit plan files: the test-writer, plan-verifier, architecture-reviewer and doc-writer read them only.
- Exception: plans for files the implementer guard blocks (agent config, hooks) are carried out by the main session under the same contract, with the founder's approval (T1 6.5).

## Guard hook

`.claude/hooks/agent-guard.sh <role>` runs as a `PreToolUse` hook declared in each agent's frontmatter. It runs on `Read|Write|Edit|Bash` and exits 2 to block a call. It is a deterministic net under the prompt rules. Its Bash checks match patterns and are not a sandbox.

- Roles: `planner`, `implementer`, `test-writer`, `plan-verifier`, `architecture-reviewer`, `doc-writer`. An unknown role blocks every call.
- All roles block reading or touching `deploy/targets/*.env`.
- Read-only Bash for the planner, reviewers and doc-writer is one function, `readonly_bash`, which takes an optional regex of commands the role may still run.
- `readonly_bash` ignores `>` inside single quotes only for a single simple command (`quote_strip_safe`, `re_quote_simple`): the original command, scanned before any text is deleted, has no backslash; and its single-quote-stripped form is one allowlisted read-only command (`grep`, `egrep`, `fgrep`, `ls`, `cat`, `head`, `tail`, `wc`, `cut`, `uniq`, `tr`, or `git log|show|diff|status|blame|rev-list|merge-base`) followed by plain arguments of `[A-Za-z0-9_./=:,%@+-]`, separated by literal spaces only. Everything else gets the strict check, where any `>` blocks the call. This allowlist decides whether `>` inside single quotes counts. Every check runs on both null-redirect forms (deleted and space-replaced) and blocks if either matches. A blocklist of commands that run a string as shell code (a shell with `-c` or reading stdin, `eval`, `source` or `.`, `xargs` with a shell, `watch`, `git -c`) is an extra layer. The guard as a whole stays a best-effort net, not a sandbox.
- `.claude/hooks/agent-guard.test.sh` holds the allow/block cases for every role. Run `bash .claude/hooks/agent-guard.test.sh` after any guard change; it prints `<n> cases, <m> failed` and exits 1 on a failure.

## Rule sources

| Rule | Agent | Source |
|---|---|---|
| Single responsibility; distinct, trigger-style descriptions | all | [S1] best-practice tips |
| Tool allowlists, plus `PreToolUse` hooks for limits that must hold | all | [S1] `tools`, `hooks`, the db-reader example; [S2] "enforce the rules that can't have exceptions" |
| CLAUDE.md is not repeated in agent bodies; subagents inherit it | all | [S1] CLAUDE.md inheritance |
| Only process skills are preloaded; design skills load on demand (Skill tool for the implementer and test-writer, reading `SKILL.md` for the planner and architecture-reviewer), since subagents don't inherit the parent's skills | planner, implementer, test-writer, architecture-reviewer | [S1] `skills` field |
| No `Agent` tool: the main session orchestrates | all | [S1] nesting needs `Agent` in `tools`; [S8] orchestrator-workers; [S2] delegating the same task doesn't improve the answer |
| Opus with high effort for planning, Sonnet for implementation | planner, implementer | [S3] `opusplan`; [S2] model choice; [S1] `model`, `effort` |
| Plan as a file with a written definition of done, built in a fresh context | planner, implementer | [S2] SPEC.md and fresh session; [S10] feature list and progress file |
| Each step has a pass/fail `Check` | planner, implementer | [S2] "give it a check to run"; [S8] ground truth from the environment |
| Only the implementer changes step markers, and only after a check passes | planner, implementer | [S10] "only by changing the status of a passes field", "after careful testing" |
| One step at a time, in dependency order | planner, implementer | [S10] incremental work |
| Report evidence as the command and its output, not "tests pass" | implementer, test-writer, plan-verifier | [S2] ask for evidence |
| No self-review of architecture or security; a fresh reviewer does it | implementer | [S2] a fresh reviewer "hasn't seen your reasoning"; [S8] evaluator-optimizer |
| No `isolation: worktree`, because the worktree branches from the default branch, not the feature branch | implementer | [S1] `isolation` |
| No `memory:` on the planner, because it auto-enables Write and Edit | planner | [S1] `memory` |
| Assumptions become **[P]** items and questions are listed, because a subagent can't ask the user | planner, doc-writer | [S1] only the final message returns **[Inference]** |
| Plans fit the implementer's skill map and verification rules | planner | Founder's brief for this suite; `implementer.md` is the single source |
| Spec style, where specs and plans live | planner, doc-writer | `CLAUDE.md` Rules, "Where things live" and "Read when" |
| Specs are found through CLAUDE.md, not hard-coded paths, so a docs layout change needs one edit | all | Founder's decision (2026-11-28) |
| Architecture, design, testing, safety and product rules are not written in the prompts; the agents read them from CLAUDE.md, the specs, the skills and INSIGHTS.md, so changing a rule needs no agent edit | all | Founder's decision (2026-11-28); [S1] CLAUDE.md inheritance |
| Read INSIGHTS.md before work; record insights at the end | planner, implementer | `CLAUDE.md` "Read when"; `.claude/skills/engineering-insights/SKILL.md` |
| Only the implementer and the main session write `INSIGHTS.md`; the other new agents list insights in their report | test-writer, plan-verifier, architecture-reviewer, doc-writer | `.claude/skills/engineering-insights/SKILL.md` (append-only routing); guard allowlists |
| Minimal first version; extras go to "Later" | planner, doc-writer | Founder feedback (2026-11-25) |
| Constraints and acceptance criteria cite stable item IDs; decisions that need an ADR are proposed under "Open questions", since the planner can't write ADRs | planner | `docs/README.md` §2, §5 |
| Test ownership: the implementer writes logic and tests; the test-writer then checks coverage and adds gap tests only; the implementer fixes code that the new failing tests expose | implementer, test-writer | Founder decision (2026-11-28) |
| Coverage means behaviour asserted by a named test, not lines run | test-writer | [S11] pr-test-analyzer "behavioral coverage rather than line coverage" |
| Expected values come from the spec or plan, never from the code's output; failing new tests are reported, not filtered out | test-writer | [S16] generators that filter failing tests "validation of bugs rather than their detection" |
| Test through the smallest boundary; mock outgoing I/O only, never the unit under test | test-writer | [S17] FastMCP testing guide |
| Check-only command forms for read-only agents; `--fix`, snapshot updates and `uv` dependency commands blocked; `uv run --locked` so a stale lockfile fails | plan-verifier, architecture-reviewer | [S1] read-only reviewer via `tools`; [S18] `lint-imports` is check-only; `uv` skill (`--locked`) |
| One verdict per step, criterion and cited ID; missing evidence is never PASS | plan-verifier | [S14] per-requirement verdicts, inconclusive without evidence |
| Implementer reports and `[x]` markers are claims, not evidence; look for counter-evidence | plan-verifier | [S15] claims "cannot alone mark a requirement MET"; [S13] over-trust and under-investigation in tool-using judges |
| Terse verdict plus evidence, no fix proposals | plan-verifier, architecture-reviewer | [S12] explanation and correction prompts raised misjudgment rates |
| Compare against the plan and its requirements, not generic advice | plan-verifier | [S2] "have the reviewer compare … against SPEC.md"; founder's brief for this agent |
| Deterministic boundary evidence first (`lint-imports`, else import lines); a missing required contract is a finding | architecture-reviewer | [S18] import-linter contracts |
| Every finding has a rule ID, `file:line` and quote or output; uncertain ones go to "Unverified"; exclusions: style, linter issues, untouched pre-existing issues, speculation | architecture-reviewer | [S11] code-review command "If you are not certain an issue is real, do not flag it" and its exclusion list |
| "No findings" is a valid result, stated with what was checked | architecture-reviewer | [S2] "A reviewer that's asked to find problems will always find *something*"; [S11] no-issue output |
| Opus with high effort for the architecture-reviewer, Sonnet for the other new agents | test-writer, plan-verifier, architecture-reviewer, doc-writer | Proposal (T1 6.9), not sourced |
| One Diátaxis kind per doc | doc-writer | [S19] |
| C4 context and container diagrams only; arc42 views as a checklist | doc-writer | [S20] "system context and container diagrams are sufficient for most software development teams"; [S21] |
| Mermaid in fenced blocks inside Markdown | doc-writer | [S22] GitHub renders Mermaid in Markdown files |
| Doc kinds and locations live in the docs conventions, not in the prompt | doc-writer | `ADR-0006`; founder's decision (2026-11-28) |
| Only the doc-writer writes `docs/dev/architecture.md` and `docs/guides/`; the implementer guard blocks Write and Edit on them | implementer, doc-writer | Founder's decision (2026-11-28); docs conventions §1 ("Written by the `doc-writer` agent"); `ADR-0006` |
| Read-only Bash: `>` inside single quotes is ignored only for a single simple allowlisted command with plain arguments and no backslash (the allowlisted read-only commands are listed under Guard hook), scanned on the original command; null-redirect forms are checked both deleted and space-replaced; re-parse forms are blocked as an extra layer | planner, plan-verifier, architecture-reviewer, doc-writer | Founder's decision (2026-11-28); architecture reviews of T2 (bypass probes); root `INSIGHTS.md` Tool & Library Notes (T2) |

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
| S11 | Anthropic official plugins, `code-review` command and `pr-review-toolkit` agents: https://github.com/anthropics/claude-plugins-official |
| S12 | Jin and Chen, LLMs misjudging correct code (2025-08-17): https://arxiv.org/abs/2508.12358 |
| S13 | Confirmation bias in tool-using LLM judges (2026-11-03, abstract only): https://arxiv.org/abs/2611.05662 |
| S14 | pytest-vnvspec, per-requirement verdicts (from search summary): https://arxiv.org/pdf/2607.17686 |
| S15 | VeriCUA, claims versus observed evidence (from search summary): https://arxiv.org/pdf/2610.40578 |
| S16 | Design choices of LLM test generators prevent them from finding bugs (2024-12): https://arxiv.org/html/2412.14137v1 |
| S17 | FastMCP testing guide: https://gofastmcp.com/development/tests.md |
| S18 | import-linter (2.17, 2026-11-18): https://pypi.org/project/import-linter/ and https://import-linter.readthedocs.io/en/stable/ |
| S19 | Diátaxis: https://diataxis.fr/start-here/ |
| S20 | C4 model diagrams: https://c4model.com/diagrams |
| S21 | arc42: https://docs.arc42.org/home/ |
| S22 | GitHub Docs, Creating diagrams: https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams |

S4–S7 shaped the skill-related rules: skills are named by their `name`, descriptions act as triggers, and bodies load on demand. Edit project skills according to them. S11–S22 shaped the test-writer, plan-verifier, architecture-reviewer and doc-writer (research for T1, 2026-11-28). S13–S15 are preprints; treat their numbers as the authors' claims.

## Known gaps

- The `researcher` limit to read-only Bash is set in its prompt only. It has no guard hook.
- There is no `Stop` hook that forces the tests and lint to run before the implementer finishes. Add one once a project has its test and lint config [S2].
- `.claude/settings.json` has no `deny` rules for `deploy/targets/*.env`. The guard does not cover Grep or Glob, and the researcher has no guard.
- There is no security reviewer agent. Use `/security-review` until one exists.
- The implementer guard blocks its protected paths (including the doc-writer's) for Write and Edit only; a Bash write such as `cp x docs/guides/a.md` is not blocked.
- The test-writer guard checks Write and Edit paths only. A file written through Bash (for example a heredoc) is not blocked; the prompt forbids it.
- Check runs by the plan-verifier can write git-ignored caches (`.pytest_cache`, `__pycache__`, `.venv`). These are not tracked files.
- Whether `lint-imports` writes a cache is unverified until import contracts exist (`B0.8`).
- No subagent structured output exists, so each report template is enforced by its prompt only.
- Commands longer than 2000 characters always get the strict `>` check, because the quote scan is slow on long input.
- Read-only Bash false blocks: outside the single-command allowlist, read-only Bash still treats any `>` as a redirect, even inside quotes. That covers a quoted `>` next to a pipe, `&&`, `;`, `!`, `2>&1`, a glob, a tab, a backslash or a double quote, and any command not on the allowlist (e.g. `grep "a>b" f`, `awk '/x>1/' f`). Words such as `rm`, `eval` or `bash -c` still block even inside quotes. Writes without `>`: the allowlist governs only the `>` check, so `rg --pre <program>` (runs a program), `uniq in out`, `git log/diff/show --output`, `sort -o`, `find -fprint`, `sed -n 'w f'` and `python3 -c` can still write files.

## Changing an agent

- Edit the agent file, then update this README's table and its source rows.
- Change implementer skills only in its **Skill map**. The planner, test-writer and architecture-reviewer read that section.
- If the docs layout changes, update CLAUDE.md ("Where things live", "Read when"), the docs conventions layout table, and the path patterns in `.claude/hooks/agent-guard.sh`: the planner's `re_plan_file`, the implementer's `re_impl_protected`, the test-writer's `re_test_path` and the doc-writer's `re_doc_path`. The agent prompts name no spec files.
- Run `bash .claude/hooks/agent-guard.test.sh` after any guard change, and add a case for each new allow or block rule. The hook blocks the implementer from editing itself.
