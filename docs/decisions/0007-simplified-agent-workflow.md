# 0007: Three subagents, permission rules instead of a guard hook

- Status: accepted, amended by ADR-0008 (one read-only `reviewer`; planning and implementing are skills; the reviewer no longer writes docs)
- Date: 2026-11-28
- Supersedes: —
- Amends: ADR-0006 (the `doc-writer` and guard-hook consequences)
- Related: ADR-0006, `docs/README.md` §6–7, `.claude/agents/README.md`

## Context

- The first work cycle (commit `3dadc64`, work report for T1 and T2) used 7 subagents: planner, implementer, test-writer, plan-verifier, architecture-reviewer, doc-writer, researcher. A regex `PreToolUse` guard (`agent-guard.sh`) limited each role.
- That cycle needed 14 subagent runs for two tooling items and hit the 5-hour usage limit. One item took 4 review rounds: each relaxation of the regex guard opened a new write bypass, and closing one opened the next.
- Each subagent starts cold and re-reads CLAUDE.md, specs, skills, INSIGHTS.md and the plan. Five agents checked the same change.
- A subagent can't ask the founder, so the planner's questions came back in 4 separate rounds.
- Adding a project or changing the docs layout meant editing the guard regexes, its tests, the agents README and the docs conventions.
- No product code exists yet. The founder prefers simplicity over security at this stage, and wants the setup easy to extend.

## Options

- **a** Keep 7 agents and fix the retro items: precise, but every run still pays the cold-start cost five times, and the guard keeps growing.
- **b** 3 agents (researcher, implementer, reviewer), with planning in the main session, result docs written by the reviewer, `tools` lists plus `permissions.deny` instead of the guard, and deterministic checks (ruff, pytest, import-linter from B0.8).
- **c** No subagents: cheapest, but no fresh-context review and web research fills the main context.

## Decision

- Option **b** (founder decision 2026-11-28).

## Consequences

- Removed: the planner, test-writer, plan-verifier, architecture-reviewer and doc-writer agents; `.claude/hooks/agent-guard.sh` and its tests.
- The main session plans in a conversation with the founder and writes the dev spec from `docs/dev/dev-spec-template.md` (`docs/README.md` §7). Subagents never edit requirement docs; after a review with no blocking findings, the reviewer updates the result docs (`docs/README.md` 3.4–3.5, founder decision 2026-11-28).
- One `reviewer` checks spec criteria, architecture rules and test gaps in a single fresh-context run. It runs at most twice per spec before the founder decides (`docs/README.md` 7.7).
- Read-only is enforced by each agent's `tools` list. `.claude/settings.json` denies reading and editing `deploy/targets/*.env` and editing `promt.txt`. Bash can still read or write those files; this is accepted for now.
- From ADR-0006, the doc layout (option a) still stands. Its consequences about the `doc-writer` and the guard's `re_doc_path` no longer apply.
- INSIGHTS.md entries are editable and pruned at the end of each stage; session notes are dropped (`engineering-insights` skill).
- Repo tooling gets no dev spec and no stage row (`docs/README.md` 6.5).
- Revisit when real feature work shows a gap this setup can't cover, for example repeated architecture breaks that import-linter misses.

## Sources

- Subagents: tool allowlists, CLAUDE.md inheritance, no nesting — https://code.claude.com/docs/en/sub-agents
- Fresh-context review, spec with a check to run, evidence over claims — https://code.claude.com/docs/en/best-practices
- Expected values from the spec, not the code's output (test generators that filter failing tests confirm bugs) — https://arxiv.org/html/2412.14137v1
