# Insights: repo-wide

Findings about both projects or the API/MCP contract between them, the server host, or repo tooling. A finding about one project, including its deploy, goes in that project's `INSIGHTS.md`. Routing: the `engineering-insights` skill, step 2.

Rules: the `sdd` plugin's `engineering-insights` skill. Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

- **2026-12-12**: A subagent waits for its own background job by running it as `<cmd>; echo "exit $?"` and then looping a foreground `timeout 170 bash -c 'until grep -q "^exit " <output file>; do sleep 5; done'` until it finds the line. Why: a completion notice reaches a subagent only when one of its own tool calls returns, and the harness moves any foreground call to the background after 180 s, whatever its timeout. Ref: review-round-time 3.2
- **2026-12-13**: On the external `trading` network, backtester's `api` answers to `backtester`, `api` and `backtester-api-1`, and `worker` to `worker` too, so an `assistant` service must not be named `api` or `worker`. Ref: `backtester/compose.yaml`, B4-mcp D-6

## What Doesn't Work

- **2026-12-12**: A plan Verification `-k` filter can select a weak test and miss the one that proves the criterion, yet `sdd-verify-plan` prints `ok (ran in check.sh)`: B2-data-view AC-3's `-k "columns or stretch"` skipped the Hypothesis golden test. Check the selection with `pytest --collect-only -k …` when writing the plan. Ref: plugin `lib/sdd/verify_plan.py`
- **2026-12-09**: Don't wait for a background check with `pgrep -f <pattern>` or stop it with `pkill -f`: both match the waiting shell, whose command line holds the pattern, so `while pgrep -f check.sh` never ends and `pkill -f` kills the caller (exit 144). Wait on a log file the command ends with `echo "exit $?"`, or on the job itself. Ref: review-b1-costs-margin 9.1, test-time-budgets D-7
- **2026-12-13**: A plan step can't change the Design canvas or wait for the founder's approval: every step sits in a `Chunks:` range, run by an `implementer` with no artifact tools and no founder contact. A "design first" spec runs its canvas round (`ui-design`, `design-sync`) in its own session before `implement`. Ref: fixes-2026-12-13 D-2, `check-spec.py` `check_chunks`
- **2026-12-26**: On a fresh server, let Ubuntu's first `apt-daily-upgrade` finish and reboot before `deploy.sh`: it restarted `containerd` mid-build, which failed with `error reading from server: EOF`. Check `systemctl show apt-daily-upgrade -p ActiveState`. Ref: `backtester/deploy/bootstrap.sh`
- **2026-12-28**: A git worktree has no `<project>/deploy/targets/*.env` (git-ignored), and a symlink to the main checkout's fails `deploy/lib.sh` `load_target` ("must be chmod 600": `stat -c %a` reads the link); hard-link it (`ln`) instead, and never symlink first: the `*.env` deny rule then blocks removing it. Ref: `assistant/deploy/lib.sh:30`
- **2026-12-26**: To move Docker volumes between hosts, copy the files, run `docker volume create`, and only then `chown 10001:999` each `_data` folder: `create` resets an existing `_data` to `root:root`, and the services (uid 10001) then can't write. Label the volumes `com.docker.compose.project` and `.volume`. Ref: `backtester/compose.yaml`

## Codebase Patterns

- **2026-12-12**: When a tooling rule narrows a shared term to an exclusive list ("a spec problem is only: …", `docs/README.md` 7.13), grep the `sdd` plugin (`../claude-sdd-marketplace`) for the term and the reviewer kind it maps to before review: on spec-outcomes, `implement` Limits 3 and `reviewer.md` Method 1 kept the older, wider meaning, which cost a review round. Same for a new state or row form in Open findings (`[!]` founder items, `- Rulings:` lines, a `(code-reviewer)` tag): on spec-anchored-flow each one opened a hole in `implement` Start and Review 1–4, `reviewer` Method 2 or `docs/README.md` 8.7, and cost a round (2026-12-13).
- **2026-12-29**: `backtester` `GET /api/v1/runs` `from` matches runs whose period overlaps it (`last_day >= from`), and a live or signal run's `last_day` is the broker day of its last stored bar, not the day it stopped or failed; so `from` can't find "runs stopped since X" (affects `assistant` briefs). Ref: `backtester` `run_index.py`, `app/live.py` `fail_stored`

## Tool & Library Notes

- **2026-12-01**: after editing an agent file (now the `sdd` plugin's `agents/*.md`), test the agent in a new session. Why: runs in the same session used the old tools list, then an intermediate version of the prompt; skills did reload at once. A new agent file isn't a usable `subagent_type` until the harness reloads agents (minutes later on 2026-12-13): start a registered read-only type told to follow the new file. Ref: plugin `agents/reviewer.md`
- **2026-12-15**: A `PreToolUse` hook's stdin JSON carries `agent_type` (the agent's `name:`) and `agent_id` for a tool call inside a subagent; for a call in the main session both keys are absent. Under `claude -p`, a hook `ask` inside a subagent prompts no one: the call is denied, and the agent sees the reason as the tool's error. Neither a new `settings.local.json` hook nor a new agent file loads mid-session: probe them with `claude -p` in a fresh session. A plugin agent's `agent_type` is namespaced, `sdd:spec-editor` (probed with `--plugin-dir`, 2026-12-22). Ref: plugin `lib/sdd/git_guard.py`
- **2026-12-12**: `sdd-verify-plan` parses only `AC-n` Verification lines, so a plan line such as `7.1 — <command>` is never run or listed; B6-table-navigation's 7.1 was covered only because its slow test runs in `check.sh --full`. Ref: plugin `lib/sdd/verify_plan.py`
- **2026-12-25**: restic `forget` groups by host and paths, and a container's host is its ID, so a job in recreated or `compose run` containers, or whose backed-up paths change, leaves groups that are never pruned. With one repository per project, run `forget --group-by ''` (one group) and give `backup` a fixed `--host`. Restic 0.18 also keeps the oldest snapshot while history is short: test with 3+. Ref: `A0-skeleton` D-6
- **2026-12-25**: `docker compose --env-file` interpolates `$` in an unquoted value: `P=ab$cd#ef` reaches the service as `ab#ef`, and compose warns with the text after `$` as an unset variable name, printing part of the secret. Single-quote any secret a person picks (MT5, Myfxbook, restic passwords). Affects `backtester` and `assistant` target files. Ref: `assistant/deploy/targets/*.env.example`
- **2026-12-28**: `sdd-ac-citations` reports `missing:` criteria when a test docstring citing several specs, some unbackticked (`A0-skeleton AC-23 …; \`A0-calendar\` AC-20`), only gains another spec: it attributes the bare-named ACs to a backticked spec. Confirmed by reverting `assistant/tests/test_status_script.py` (then none missing); not a lost test. Ref: `assistant/tests/test_status_script.py:1`
- **2026-12-29**: The founder's local MT5 terminal (`~/.mt5`) turns Algo Trading off on any account switch (`common.ini` `[Experts] Account=1`; `order_send` then gives 10027) and needs the founder's click; switch with `mt5.initialize(path, login=, server=)` (`mt5.login` without password: `-2 Invalid params`). After one switch its UI froze; `wine taskkill /IM terminal64.exe` and a restart fixed it. Ref: `~/.local/share/trading-assistant/myfxbook-check/mt5/switch.py`
- **2026-12-10**: `WARN unmarked slow` from `check.sh` (`backtester` and `assistant`; also under `sdd-verify-plan`) is mostly noise: dev-host fsync stalls on SQLite and file tests (hence pytest's basetemp in `/dev/shm`) and CPU load from `npm run check` beside pytest. Confirm a WARN by running that test alone with `--durations=0` before marking or rewriting it. Ref: `backtester/tests/conftest.py` `pytest_configure`, `backtester/check.sh`, `assistant/check.sh`

## Recurring Errors & Fixes

_None yet._

## Open Questions

_None yet._
