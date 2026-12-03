# Plan: agent workflow

Plan for the repo tooling that takes a stage item from requirement to merge. Conventions are in [docs/README.md](../../README.md); tooling plans have no `spec.md` (6.4).

- Status: in progress
- Branch: `tooling/agent-workflow`
- Founder said implement on 2026-12-01; §6 items marked **[P]** and blocking phase 4 are still open.
- Temporary: nothing cites this file. It is deleted when phase 4 is done or dropped; the result lives in `.claude/` and `docs/README.md`.
- 2026-12-03: docs moved to the spec layout (`docs/README.md` §1). Dev specs became `docs/specs/<id>/spec.md` + `plan.md`; ADRs were folded into `docs/architecture.md` and the "Why" list in `.claude/agents/README.md`. Items marked `[x]` keep their old paths.

## 1. Target flow

```mermaid
flowchart TD
    REQ["Requirement: BTS / BIZ, stage item"] --> PLAN["1 Plan: skill plan-spec, session A"]
    PLAN --> SPEC["2 Spec check: check-spec.py"]
    SPEC -- fail --> PLAN
    SPEC -- pass --> G1{{"Gate 1: founder says implement"}}
    G1 --> IMPL["3 Implement: skill implement-spec, new session B"]
    IMPL --> CHECK["4 Checks: check.sh"]
    CHECK -- fail --> IMPL
    CHECK -- pass --> REV["5 Review: agent reviewer, fresh context"]
    REV -- "code problem, round 1" --> IMPL
    REV -- "spec problem, or round 2 still blocks" --> F{{"Founder decides"}}
    F -- "spec change" --> PLAN
    F -- "fix" --> IMPL
    REV -- "nothing blocking" --> DOCS["6 Result docs and INSIGHTS: session B or a new one"]
    DOCS --> G2{{"Gate 2: founder merges"}}
    G2 --> DONE["7 Stage end: deploy, Done when, stage coverage"]
```

- **1.1** The spec file carries the work between steps. Each step can start with a clean context.
- **1.2** Steps 3–6 can run by hand or through `dev.sh` (phase 4), with the same skills, scripts and agent.
- **1.3** After gate 1, one session at a time writes: code, tests, findings, result docs. Agents only judge.
- **1.4** Requirements are checked three times: mapped (step 2), met (step 5), complete per stage (step 7).
- **1.5** Progress lives on disk, not in the session: step markers and Open findings in the spec, changes in the working tree. A new session can continue after any step, before a fix round, and before step 6.

| Part | Type | Writes |
|---|---|---|
| `plan-spec` | skill | `spec.md` and `plan.md`, the spec's row in `roadmap.md` §7 |
| `check-spec.py` | script | nothing |
| `implement-spec` | skill | code, tests, spec status and markers, Open findings, result docs, `INSIGHTS.md` |
| `check.sh` | script, one per project | nothing tracked |
| `reviewer` | agent | nothing; returns findings |
| `dev.sh` | script | worktree, branch, commits (6.2) |

## 2. Practices

| # | Practice | Where | Source |
|---|---|---|---|
| P1 | Simplest setup that works | 3.1.5, 3.4.2 | [Anthropic 2024](https://www.anthropic.com/engineering/building-effective-agents), [2026](https://www.anthropic.com/engineering/harness-design-long-running-apps) |
| P2 | One writer; other agents only judge | 1.3, 3.1.4 | [Cognition](https://cognition.com/blog/multi-agents-working) |
| P3 | Separate, sceptical evaluator with clear criteria | 3.1.4, 3.3.3 | [Anthropic 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps) |
| P4 | Review correctness, skip style | 3.1.4 | [Claude Code](https://code.claude.com/docs/en/best-practices) |
| P5 | Interview, then spec, then a fresh session | 3.1.2, 3.1.3 | [Claude Code](https://code.claude.com/docs/en/best-practices) |
| P6 | Pass/fail checks; rules enforced by scripts | 3.2.1, 3.2.3 | [Claude Code](https://code.claude.com/docs/en/best-practices), [OpenAI](https://openai.com/index/harness-engineering/) |
| P7 | Procedures as skills, tested before they grow | 3.1.2, 3.1.3, 3.3.4 | [Claude skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices) |
| P8 | Programmatic gates and stop limits | 3.2.1, 3.2.3, 3.4.2 | [Anthropic 2024](https://www.anthropic.com/engineering/building-effective-agents) |
| P9 | Short agent map | 3.1.6 | [OpenAI](https://openai.com/index/harness-engineering/), [arXiv 2602.11988](https://arxiv.org/abs/2602.11988) (abstract only) |

## 3. Phases

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 Stages

- **3.1.1** [x] ADR-0008, amending ADR-0007: skills per stage, one read-only agent, the rejected options and the sources from §2. Mark ADR-0007 (`docs/README.md` 5.3).
- **3.1.2** [x] `.claude/skills/plan-spec/SKILL.md`, argument: stage item IDs.
  - Reads the stage item, the BTS/BIZ items it cites, ADRs, `INSIGHTS.md` and the code it touches.
  - Asks the founder all open questions in one batch. If nobody can answer, it lists them in the spec's Open questions and stops.
  - Maps every in-scope ID to an acceptance criterion or to Scope → Out.
  - Runs `check-spec.py` once it exists (3.2.1), then stops. It never starts the implementation.
  - Starting point: "Method" and "Conflict check" in `git show 8864396:.claude/agents/planner.md`.
- **3.1.3** [x] `.claude/skills/implement-spec/SKILL.md`, argument: spec path.
  - Takes over the status handling, limits and method of `implementer.md`, except the items below.
  - Runs in a session that did not write the spec.
  - Being started by the founder, directly or through `dev.sh`, is the acceptance. There is no `accepted` status.
  - On `draft`: stops if the working tree has changes other than the spec and its `dev-plan.md` row, then sets `in progress`. This replaces `Dirty before start:`.
  - A question: asks the founder if present; otherwise marks the step `[!]` and reports it.
  - After `check.sh` passes, calls `reviewer` and writes its blocking findings into Open findings.
  - May reject a code finding with `[-]` and a written reason; the founder sees it at gate 2. May not reject a missing or unmet requirement.
  - A spec problem goes to the founder. After 2 rounds that still block, it stops (`docs/README.md` 7.7).
  - When nothing blocks, updates result docs and `INSIGHTS.md`.
  - Marks each step as soon as its `Check` passes, so another session can continue from there (1.5).
  - Reads only the files its step needs, and loads only the skills its step names.
  - Under `dev.sh`, the script runs the checks and the review and hands the results back (3.4.2).
- **3.1.4** [x] Trim `.claude/agents/reviewer.md`.
  - `tools`: drop Write and Edit. Drop the Comments, Docs and Open findings steps.
  - Opens the source text of the stage item and of each cited requirement. One met / not met row per ID, with evidence.
  - A requirement in scope but missing from the spec is a blocking `spec` finding.
  - Reports correctness, unmet requirements, broken rules, test gaps and scope. No style.
- **3.1.5** [x] Remove `.claude/agents/implementer.md` and `researcher.md`. Their work goes to `implement-spec` and to the built-in agents.
- **3.1.6** [x] Update the docs to match: `.claude/agents/README.md` (flow, stage end 1.4), `.claude/skills/README.md`, `CLAUDE.md`, `docs/README.md` 3.4–3.6, 4.2, 6.1 and §7, `docs/dev/dev-spec-template.md`. `CLAUDE.md` doesn't get longer.

**Done when:** `grep -rnE "implementer|researcher|Dirty before start" CLAUDE.md docs/README.md docs/dev/dev-spec-template.md .claude/agents .claude/skills/README.md` finds nothing; `check-adrs.py` passes; a `reviewer` run leaves `git status --porcelain` unchanged.

### 3.2 Checks

- **3.2.1** [x] `.claude/hooks/check-spec.py <spec>` fails when:
  - a cited ID does not exist;
  - an ID on the `Stage:` line, or a BTS/BIZ item that stage item cites, has neither a criterion nor an Out entry;
  - an Out entry for such an ID gives no reason;
  - there are more than 8 steps, or a required section is missing.
- **3.2.2** [x] `check-spec.py --coverage` lists BTS/BIZ items that no stage item cites. `check-spec.py --stage B1` lists the stage's items that no `done` spec covers.
- **3.2.3** [ ] `<project>/check.sh`: ruff check, ruff format check, `lint-imports`, pytest, in check-only form. It stops on the first failure, prints only failures and one summary line per check, and needs no MT5. Tests that need MT5 carry a pytest marker and run on the server only. Written in the pilot (3.3.1).
- **3.2.4** [x] Add the missing BTS/BIZ IDs to `backtester-plan.md` and `agents-plan.md`. The founder decides each requirement that no stage covers.

**Done when:** `check-spec.py` fails on one broken sample per rule in 3.2.1 and passes on a good one; `--coverage` lists only items the founder has marked as not planned.

### 3.3 Pilot

- **3.3.1** [ ] Run B0.8 through steps 1–6 by hand, with the part of B0.7 it needs (project skeleton, no deploy) and `check.sh`.
- **3.3.2** [ ] Record per step: usage, peak context, compactions, founder interruptions, findings by kind, rounds.
- **3.3.3** [ ] Reviewer test: plant 5 defects in a copy (missing requirement, layer break, weak test, out-of-scope file, wrong boundary). Run `reviewer` on Sonnet and on Opus. Record found, missed and false alarms. The founder picks the model.
- **3.3.4** [ ] Skill test: rerun one step without `ruff`, `uv`, `ty`, `python-testing-patterns`. Propose removing the ones that change nothing.
- **3.3.5** [ ] Fix what the pilot shows. Each new rule names the pilot failure it fixes.

**Done when:** the B0.8 spec is `done`, and the founder has seen the results of 3.3.2–3.3.4 and decided to start phase 4, or not.

### 3.4 Background runs

- **3.4.1** [ ] Spike, recorded in root `INSIGHTS.md`:
  - does `--agent` work with `-p`;
  - does `claude -p "/implement-spec <path>"` load the skill;
  - what does the git hook's `ask` do in `-p` with the chosen permission mode;
  - do the permission deny rules still apply.
- **3.4.2** [ ] `./dev.sh <spec>`: worktree → `implement-spec` → `check.sh` → `reviewer` (structured output) → at most 2 rounds → notify.
  - Each fix round and step 6 is a new session that starts from the spec and the diff (1.5).
  - Refuses a spec that fails `check-spec.py` or has a blocking question with no **[P]** answer.
  - Stops on a spec problem, a `[!]` step, the round limit or the budget limit, and says which.
  - Permission mode and budget per run: 6.4.
- **3.4.3** [ ] Background sessions make no git writes. The script does what 6.2 allows. Push and merge stay with the founder.

**Done when:** one real spec goes from `./dev.sh` to ready-to-merge with no input from the founder, and one run with a planted spec problem stops and notifies.

## 4. Limits

- **4.1** `check-spec.py` shows that a requirement is mapped, not that its criterion is good. Gate 1 and step 5 cover that.
- **4.2** MT5 behaviour is proven only on the server (step 7). There is one terminal, so background runs never use it.
- **4.3** Until phase 4, the round limit and the fresh session are rules in text.
- **4.4** The reviewer keeps Bash, so read-only is not fully enforced (accepted, `.claude/agents/README.md` Why).

## 5. Later

- **5.1** Parallel specs in separate worktrees
- **5.2** Stop hook that blocks finishing while `check.sh` fails
- **5.3** Plan review in a fresh context before gate 1
- **5.4** Recurring docs and drift clean-up run
- **5.5** Orchestrator agent, agent memory, auto-merge

## 6. Open questions

- **6.1** Replace `implementer` and `researcher` as in 3.1? Yes (founder, 2026-12-01).
- **6.2** May `dev.sh` create a worktree and branch, and commit there? **[P]** Yes; no push, no merge. (blocking phase 4)
- **6.3** Pilot item: B0.8? Yes (founder, 2026-12-01).
- **6.4** Permission mode and budget per background run? **[P]** `dontAsk` with an allowlist; the founder sets the budget after 3.3.2. (blocking phase 4)
- **6.5** How does `dev.sh` notify: terminal, email, Telegram? **[P]** Terminal and desktop notification. (blocking phase 4)
