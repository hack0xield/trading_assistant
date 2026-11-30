# 0008: Skills per workflow stage, one read-only agent

- Status: accepted
- Date: 2026-12-01
- Supersedes: —
- Amends: ADR-0007 (the three agents become one read-only `reviewer`; planning and implementing become skills; the reviewer no longer writes docs or findings)
- Related: ADR-0007, `docs/README.md` §3, §4, §7, `.claude/agents/README.md`

## Context

- In ADR-0007's setup three roles write during one spec: the main session, the `implementer` and the `reviewer`. A handover between them loses the reasons behind decisions, and the rules for who may write what take up much of `CLAUDE.md` and `docs/README.md`.
- A subagent can't ask the founder. An implementer with a question has to stop and come back through the main session.
- The main session that plans a spec also drives its implementation, so the plan conversation stays in context.
- The reviewer checks the spec's own criteria. A requirement the spec leaves out is never noticed.
- The reviewer that judges the work also edits docs, so it needs Write and Edit.
- The steps are not scripted, so they can't run in the background later.

## Options

- **a** Keep ADR-0007's three agents: no change, but the problems above stay.
- **b** A skill per stage (`plan-spec`, `implement-spec`), run in separate sessions, and one read-only `reviewer`; the spec file carries the work between sessions. Scripts check what can be checked.
- **c** An orchestrator agent that runs planner, implementer and reviewer agents, with agent memory and auto-merge: least founder time, but several writers, high usage, and the problems of ADR-0007's first cycle.

## Decision

- Option **b** (founder decision 2026-12-01).

## Consequences

- Removed: the `implementer` and `researcher` agents. `implement-spec` implements; built-in agents do wide reading.
- From ADR-0007, these no longer apply: the three-agent list, planning without a skill, and the reviewer updating result docs. The guard-hook removal, `permissions.deny`, the 2-round limit, insights pruning and "repo tooling gets no dev spec" still stand.
- After the founder says implement, one session at a time writes: code, tests, findings, result docs. The reviewer only judges and returns findings.
- The spec is written in one session and implemented in another. Progress is on disk (markers, Open findings, working tree), so any session can continue.
- The reviewer opens the source requirements and gives one met / not met row per ID. `check-spec.py` checks that every requirement in scope is mapped.
- A finding about the code may be rejected with a written reason; a missing or unmet requirement may not.
- A dev spec starts from a clean working tree, so the list of files that were dirty before start is gone.
- The reviewer keeps Bash, so read-only is not fully enforced (as in ADR-0007).
- Until a script runs the flow, the round limit and the fresh session are rules in text.
- Revisit after the B0.8 pilot.

## Sources

- Simplest setup that works; programmatic gates and stop limits — https://www.anthropic.com/engineering/building-effective-agents
- Separate sceptical evaluator with clear criteria; drop harness parts that aren't needed — https://www.anthropic.com/engineering/harness-design-long-running-apps
- One writer; other agents only judge — https://cognition.com/blog/multi-agents-working
- Interview, then spec, then a fresh session; review correctness, not style; pass/fail checks — https://code.claude.com/docs/en/best-practices
- Rules enforced by scripts; short agent map — https://openai.com/index/harness-engineering/
- Procedures as skills, tested before they grow — https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- Context files for agents: keep the map short (abstract only) — https://arxiv.org/abs/2602.11988
