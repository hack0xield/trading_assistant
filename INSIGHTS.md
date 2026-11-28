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
- **2026-11-28**: In a regex-based read-only Bash guard, a blocklist of re-parse forms is never complete: the T2 reviews got a `>` past it with `trap`, `script -c`, `flock -c`, `ssh`, `make --eval`, arithmetic on array subscripts, comments or heredocs that open quotes a scanner can't see, and function definitions (`grep () ( trap 'echo x > f' EXIT ); grep`) that beat per-segment first-word checks. So ignore a `>` inside single quotes only on a tight allowlist: the original command (scanned before any text is deleted) has no backslash, and its single-quote-stripped form is a single simple command, one allowlisted read-only word and then plain arguments `[A-Za-z0-9_./=:,%@+-]` separated by literal spaces. Run every other check on both null-redirect forms (deleted and space-replaced), since each form alone hides something (`r2>&1m x`, `echo a-2>&1>f`). Why: a quote scanner can't see bash's own parsing, and only a whole-line regex over one simple command is easy to audit; anything else gets the strict check. Ref: `.claude/hooks/agent-guard.sh:88`

## Recurring Errors & Fixes

_None yet._

## Session Notes

- **2026-11-28**: Added `planner` and `implementer` subagents plus the `.claude/hooks/agent-guard.sh` PreToolUse guard; the suite map and rule sources are in `.claude/agents/README.md`. The planner reads the implementer's Skill map, so implementer skills change only there. Ref: `.claude/agents/README.md`
- **2026-11-28**: Added `architecture-reviewer`, `plan-verifier`, `test-writer` and `doc-writer` subagents (plan `docs/dev/T1-agent-suite-reviewers-writers.md`), each with its own `agent-guard.sh` role; read-only roles share `readonly_bash`. Guard cases live in `.claude/hooks/agent-guard.test.sh`, so run it after any guard edit. The Skill map in `implementer.md` now has three readers (planner, test-writer, architecture-reviewer). Ref: `.claude/agents/README.md`

## Open Questions

_None yet._
