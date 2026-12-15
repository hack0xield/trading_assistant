# Insights: repo-wide

Findings about both projects or the API/MCP contract between them, the server host, or repo tooling. A finding about one project, including its deploy, goes in that project's `INSIGHTS.md`. Routing: the `engineering-insights` skill, step 2.

Rules: the `engineering-insights` skill (`.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

- **2026-12-12**: A subagent waits for its own background job by running it as `<cmd>; echo "exit $?"` and then looping a foreground `timeout 170 bash -c 'until grep -q "^exit " <output file>; do sleep 5; done'` until it finds the line. Why: a completion notice reaches a subagent only when one of its own tool calls returns, and the harness moves any foreground call to the background after 180 s, whatever its timeout. Ref: review-round-time 3.2
- **2026-12-13**: On the external `trading` network, backtester's `api` answers to `backtester`, `api` and `backtester-api-1`, and `worker` to `worker` too, so an `agents` service must not be named `api` or `worker`. Ref: `backtester/compose.yaml`, B4-mcp D-6

## What Doesn't Work

- **2026-12-12**: A plan Verification `-k` filter can select a weak test and miss the one that proves the criterion, yet `verify-plan.py` prints `ok (ran in check.sh)`: B2-data-view AC-3's `-k "columns or stretch"` skipped the Hypothesis golden test. Check the selection with `pytest --collect-only -k …` when writing the plan. Ref: `.claude/hooks/verify-plan.py`
- **2026-12-09**: Don't wait for a background check with `pgrep -f <pattern>` or stop it with `pkill -f`: both match the waiting shell, whose command line holds the pattern, so `while pgrep -f check.sh` never ends and `pkill -f` kills the caller (exit 144). Wait on a log file the command ends with `echo "exit $?"`, or on the job itself. Ref: review-b1-costs-margin 9.1, test-time-budgets D-7
- **2026-12-13**: A plan step can't change the Design canvas or wait for the founder's approval: every step sits in a `Chunks:` range, run by an `implementer` with no artifact tools and no founder contact. A "design first" spec runs its canvas round (`ui-design`, `design-sync`) in its own session before `implement`. Ref: fixes-2026-12-13 D-2, `check-spec.py` `check_chunks`
- **2026-12-13**: Per-step e2e runs miss regressions in shared UI: `B4-launcher`'s Launch link widened `TopBar.tsx` and broke `data-view.spec.ts` "no sideways scroll at 360 px" unseen, since `check.sh` runs no Playwright and steps run only their own e2e files. Run the whole e2e suite (about 60 s) when a step touches `web/src/components/` or `lib/`. Ref: fixes-2026-12-13 R0.2

## Codebase Patterns

- **2026-12-12**: When a tooling rule narrows a shared term to an exclusive list ("a spec problem is only: …", `docs/README.md` 7.13), grep `.claude/` for the term and the reviewer kind it maps to before review: on spec-outcomes, `implement` Limits 3 and `reviewer.md` Method 1 kept the older, wider meaning, which cost a review round. Same for a new state or row form in Open findings (`[!]` founder items, `- Rulings:` lines, a `(code-reviewer)` tag): on spec-anchored-flow each one opened a hole in `implement` Start and Review 1–4, `reviewer` Method 2 or `docs/README.md` 8.7, and cost a round (2026-12-13).

## Tool & Library Notes

- **2026-12-01**: after editing `.claude/agents/*.md`, test the agent in a new session. Why: runs in the same session used the old tools list, then an intermediate version of the prompt; skills did reload at once. A new agent file isn't a usable `subagent_type` until the harness reloads agents (minutes later on 2026-12-13): start a registered read-only type told to follow the new file. Ref: `.claude/agents/reviewer.md`
- **2026-12-12**: The Vultr server sits behind a Vultr Firewall Group that allowed only SSH: with ufw open, packets for 80/443 never reached `enp1s0` (tcpdump). A new public port needs the group's rule (HTTP/HTTPS presets) and a rerun of `deploy/bootstrap.sh server` for ufw. Ref: B2-run-viewer AC-45, AC-49
- **2026-12-15**: A `PreToolUse` hook's stdin JSON carries `agent_type` (the agent's `name:`) and `agent_id` for a tool call inside a subagent; for a call in the main session both keys are absent. Under `claude -p`, a hook `ask` inside a subagent prompts no one: the call is denied, and the agent sees the reason as the tool's error. Neither a new `settings.local.json` hook nor a new agent file loads mid-session: probe them with `claude -p` in a fresh session. Ref: `.claude/hooks/git-guard.py`
- **2026-12-12**: `.claude/hooks/verify-plan.py` parses only `AC-n` Verification lines, so a plan line such as `7.1 — <command>` is never run or listed; B6-table-navigation's 7.1 was covered only because its slow test runs in `check.sh --full`. Ref: `verify-plan.py`
- **2026-12-14**: `npm run test -- <file> -t AC-n` exits 0 when no test title matches, so `verify-plan.py` prints `ok` for a criterion with no test (B3-live-view AC-20); pytest `-k` exits 5 and is caught. Check each `-t` criterion's title exists before trusting its `ok`. Ref: `verify-plan.py`, B3-live-view R1.3

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
