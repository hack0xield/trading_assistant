# Insights: backtester

Findings about `backtester` only, including its deploy. Findings about both projects, the server host or repo tooling go in `../INSIGHTS.md`.

Rules: the `engineering-insights` skill (`../.claude/skills/engineering-insights/`). Entries are at most 2 lines; edit or delete them when they go stale. Entry format:

```
- **YYYY-MM-DD**: <specific fact and what to do>. Why: <cause>. Ref: `path:line`
```

## What Works

- **2026-12-06**: WineHQ staging `11.23~trixie-1` in Docker runs `mt5setup.exe /auto` (about 30 s, then the terminal's first run exits by itself) and `terminal64.exe /portable` logs in from `/config:` in about 50 s on a fresh volume, 12 s after a restart or a terminal kill; the image builds in about 2 min. Ref: `mt5bridge/Dockerfile`, `tests/test_mt5_container.py`
- **2026-12-06**: The `mt5` container uses about 370 MiB of memory and 3 % CPU at steady state (11 min healthy, logged in, no charts or EAs). Size the server for that plus Wine's spike at start. Ref: B0-mt5-terminal 7.4, `docker stats --no-stream backtester-mt5`
- **2026-12-06**: `MetaQuotes-Demo` server time is `Europe/Athens` (EET/EEST, EU DST dates), i.e. Kyiv time, not New York + 7. Measured: in the US/EU DST gap week 2026-10-26..30, 08:30 ET releases spike at 14:30 server (15:30 in normal weeks); Friday's last tick 23:59:56 server = NY close. Ref: `brokers/metaquotes-demo.json`
- **2026-12-06**: `MetaQuotes-Demo` daily break follows New York, not server or Kyiv midnight. Normal weeks: FX has no M1 gap at 00:00 server, XAUUSD breaks 23:00–01:00 server. Gap week 2026-10-26..30 (M1): FX rollover gaps 22:54–23:01 and Friday close 23:00 server; XAUUSD break 23:00–00:00 (CME 18:00 ET reopen). Ref: B0-mt5-bridge AC-29
- **2026-12-06**: `MetaQuotes-Demo` gap-week opens over 2024–2026 (H1, spring has no M1): FX weeks always open Monday 00:00 server; Friday closes at 23:00 server in spring gap weeks (17:00 EDT under EET). Ref: weekly first H1 bars via `bars`
- **2026-12-06**: `MetaQuotes-Demo` broker names are `EURUSD`, `GBPUSD`, `XAUUSD` with no suffix (bridge `symbols`: known); no crypto symbols. The demo account is hedging (`margin_mode` 2 from `account`). Ref: `brokers/metaquotes-demo.json`
- **2026-12-06**: Bridge timings on `local` (spec 7.4): 71,063 EURUSD M1 bars in 0.42 s; 873,727 ticks in 3.25 s (a 1,460,875-tick range is refused in 1.45 s). A 100,000-bar M1 request isn't possible: the terminal held only ~71k M1 bars. Ref: `tests/test_mt5_bridge_container.py`

## What Doesn't Work

- **2026-12-06**: WineHQ stable 9.0, 10.0 and 11.0 can't run MT5 build 6380: `terminal64.exe` (and on 11.0 also `mt5setup.exe`) stops at "A debugger has been found running in your system". `seccomp=unconfined`, `--privileged` and Windows version win10/win11 don't help. Use staging. Ref: WineHQ bug 57950

## Codebase Patterns

- **2026-12-06**: `mt5` container tests may delete the `backtester_mt5-terminal` volume, with `deploy/targets/local.env` only, to prove a fresh start; any other target file is refused. Why: founder's exception to `deploy-ops` 5.2 for AC-1. Ref: `docs/specs/backtester/B0-mt5-terminal/spec.md` AC-1

## Tool & Library Notes

- **2026-12-06**: The MT5 portable folder's `logs/` also holds `metaeditor.log`; the terminal journal is only `YYYYMMDD.log` (UTF-16 LE), so glob `[0-9]{8}.log`, not `*.log`. The account store is `Config/accounts.dat` (capital C). Ref: `mt5bridge/mt5ctl.py` `_newest_log`
- **2026-12-06**: MT5 build 6380 starts a built-in MCP server on `127.0.0.1:22346` inside the container (journal line `MCP started on ...`); it is not published. Ref: B0-mt5-terminal AC-10
- **2026-12-06**: `copy_rates_range` returns nothing when `from` is before the terminal's local history, even if the range overlaps it, or one stray bar from outside the range; the bridge drops out-of-range rows. Fetch history from the newest end. Ref: `mt5bridge/bridge.py` `_op_bars`
- **2026-12-06**: The terminal keeps ~3 months of M1 (from 2026-08-31, then 2026-09-28 after a restart), M5 from 2026-03, H1 from 2024-01-02. Input for B0.5 (`B0-data-sources`). Ref: spike `bars` probes
- **2026-12-06**: `MetaQuotes-Demo` demo expiry has no official rule: MQL5 forum reports deletion after about 1 month without a login; MT5 help says an expired demo is deleted and the journal says so. Ref: https://metatrader5.com/en/terminal/help/start_advanced/account_manage, https://www.mql5.com/en/forum/271539

## Recurring Errors & Fixes

- **2026-12-06**: `wine python.exe ...` fails with "ShellExecuteEx failed: File not found" because the Python installer runs with `PrependPath=0`. Call `C:\Python312\python.exe`, or rely on `WINEPATH=C:\Python312` set in the image. Ref: `mt5bridge/Dockerfile` ENV
- **2026-12-06**: `order_send` answers retcode 10027 `AutoTrading disabled by client` until Algo Trading is on: the startup config sets `[Experts] AllowLiveTrading=1`, `Enabled=1` (founder, 2026-12-06). Ref: `mt5bridge/mt5ctl.py` `startup_config`

## Open Questions

- **2026-12-06**: On `docker stop` the terminal (Wine) exits about 20 ms after SIGTERM, so the 60 s grace period goes unused. Unverified whether MT5 saves its data then; a WM_CLOSE (`wine taskkill /im terminal64.exe`, no `/f`) may be the graceful path. Check before B0-mt5-bridge or the server deploy. Ref: `mt5bridge/mt5ctl.py` `launch`
- **2026-12-06**: `app` waits for `mt5` healthy, but `mt5-check` doesn't prove the bridge listens: right after a cold start `bt mt5 …` may get `MT5 bridge unavailable` while the bridge runs `initialize()`. Unverified; B0-deploy-skeleton's health checks should cover it. Ref: `compose.yaml` `app.depends_on`
