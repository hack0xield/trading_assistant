# Insights: backtester

Findings about `backtester` only, including its deploy. Findings about both projects, the server host or repo tooling go in `../INSIGHTS.md`.

Rules: the `engineering-insights` skill (`../.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

- **2026-12-06**: WineHQ staging `11.23~trixie-1` in Docker runs `mt5setup.exe /auto` (about 30 s, then the terminal's first run exits by itself) and `terminal64.exe /portable` logs in from `/config:` in about 50 s on a fresh volume, 12 s after a restart or a terminal kill; the image builds in about 2 min. Ref: `mt5bridge/Dockerfile`, `tests/test_mt5_container.py`
- **2026-12-06**: The `mt5` container uses about 370 MiB of memory and 3 % CPU at steady state (11 min healthy, logged in, no charts or EAs). Size the server for that plus Wine's spike at start. Ref: B0-mt5-terminal 7.4, `docker stats --no-stream backtester-mt5`

## What Doesn't Work

- **2026-12-06**: WineHQ stable 9.0, 10.0 and 11.0 can't run MT5 build 6380: `terminal64.exe` (and on 11.0 also `mt5setup.exe`) stops at "A debugger has been found running in your system". `seccomp=unconfined`, `--privileged` and Windows version win10/win11 don't help. Use staging. Ref: WineHQ bug 57950

## Codebase Patterns

- **2026-12-06**: `mt5` container tests may delete the `backtester_mt5-terminal` volume, with `deploy/targets/local.env` only, to prove a fresh start; any other target file is refused. Why: founder's exception to `deploy-ops` 5.2 for AC-1. Ref: `docs/specs/backtester/B0-mt5-terminal/spec.md` AC-1

## Tool & Library Notes

- **2026-12-06**: The MT5 portable folder's `logs/` also holds `metaeditor.log`; the terminal journal is only `YYYYMMDD.log` (UTF-16 LE), so glob `[0-9]{8}.log`, not `*.log`. The account store is `Config/accounts.dat` (capital C). Ref: `mt5bridge/mt5ctl.py` `_newest_log`
- **2026-12-06**: MT5 build 6380 starts a built-in MCP server on `127.0.0.1:22346` inside the container (journal line `MCP started on ...`); it is not published. Ref: B0-mt5-terminal AC-10

## Recurring Errors & Fixes

- **2026-12-06**: `wine python.exe ...` fails with "ShellExecuteEx failed: File not found" because the Python installer runs with `PrependPath=0`. Call `C:\Python312\python.exe`, or rely on `WINEPATH=C:\Python312` set in the image. Ref: `mt5bridge/Dockerfile` ENV

## Open Questions

- **2026-12-06**: On `docker stop` the terminal (Wine) exits about 20 ms after SIGTERM, so the 60 s grace period goes unused. Unverified whether MT5 saves its data then; a WM_CLOSE (`wine taskkill /im terminal64.exe`, no `/f`) may be the graceful path. Check before B0-mt5-bridge or the server deploy. Ref: `mt5bridge/mt5ctl.py` `launch`
