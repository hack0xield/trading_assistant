# Insights: repo-wide

Findings about both projects or the API/MCP contract between them, the server host, or repo tooling. A finding about one project, including its deploy, goes in that project's `INSIGHTS.md`. Routing: the `engineering-insights` skill, step 2.

Rules: the `engineering-insights` skill (`.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

_None yet._

## What Doesn't Work

_None yet._

## Codebase Patterns

_None yet._

## Tool & Library Notes

- **2026-12-01**: after editing `.claude/agents/*.md`, test the agent in a new session. Why: runs in the same session used the old tools list, then an intermediate version of the prompt; skills did reload at once. Ref: `.claude/agents/reviewer.md`

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
