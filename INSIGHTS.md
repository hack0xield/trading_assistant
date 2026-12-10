# Insights: repo-wide

Findings about both projects or the API/MCP contract between them, the server host, or repo tooling. A finding about one project, including its deploy, goes in that project's `INSIGHTS.md`. Routing: the `engineering-insights` skill, step 2.

Rules: the `engineering-insights` skill (`.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

_None yet._

## What Doesn't Work

- **2026-12-09**: Don't wait for a background check with `pgrep -f <pattern>` or stop it with `pkill -f`: both match the waiting shell, whose command line holds the pattern, so `while pgrep -f check.sh` never ends and `pkill -f` kills the caller (exit 144). Wait on a log file the command ends with `echo "exit $?"`, or on the job itself. Ref: review-b1-costs-margin 9.1, test-time-budgets D-7

## Codebase Patterns

_None yet._

## Tool & Library Notes

- **2026-12-01**: after editing `.claude/agents/*.md`, test the agent in a new session. Why: runs in the same session used the old tools list, then an intermediate version of the prompt; skills did reload at once. Ref: `.claude/agents/reviewer.md`
- **2026-12-04**: to measure a session's or subagent's token use, sum `message.usage` over the `assistant` lines of `~/.claude/projects/<project-dir>/<session>.jsonl`; subagents are in `<session>/subagents/*.jsonl` with the agent type in `*.meta.json`. Why: no built-in per-step report; the B0.8 implement session was `7597aea2`. Ref: `docs/specs/agent-workflow/flow-setup/plan.md` 3.3.2
- **2026-12-09**: `verify-plan.py` cannot tell that a Verification line names the wrong test file: B1-costs-margin pointed AC-4/7/8/11/14–16 at `test_broker.py` while the tests were in `test_costs.py`, and every line passed. A planner names the file that will hold the AC's test. Ref: `.claude/hooks/verify-plan.py`
- **2026-12-10**: `verify-plan.py` runs a Verification line's first backticked text as a command, so a line that starts with a doc path (`backtester/INSIGHTS.md` holds…) is reported `FAIL` with `No such file or directory`. A doc to read starts with prose, as the `manual` lines do. Ref: B1-run-memory-warning plan AC-14

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
