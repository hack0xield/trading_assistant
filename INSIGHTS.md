# Insights: repo-wide

Findings that span `backtester/` and `agents/`, or cover the server, deploy or repo tooling. Findings for a single project go in that project's `INSIGHTS.md`.

Written by the `engineering-insights` skill (`.claude/skills/engineering-insights/`).
**Append-only:** add one bullet to the end of a section, and never reword or delete. Pruning is a human review step. Entry format:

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

- **2026-11-28**: In bash `[[ $x =~ ... ]]`, keep each regex in a variable (`re='(^|[^-=])>'; [[ $x =~ $re ]]`). A bare `>` in the literal is a parse error, and a GNU `\>` is a word-end anchor, not a literal. Why: bash tokenises the `[[ ]]` body before regcomp sees it; a parse error made the guard exit 2 and block every call. Ref: `.claude/hooks/agent-guard.sh:21`

## Recurring Errors & Fixes

_None yet._

## Session Notes

- **2026-11-28**: Added `planner` and `implementer` subagents plus the `.claude/hooks/agent-guard.sh` PreToolUse guard; the suite map and rule sources are in `.claude/agents/README.md`. The planner reads the implementer's Skill map, so implementer skills change only there. Ref: `.claude/agents/README.md`

## Open Questions

_None yet._
