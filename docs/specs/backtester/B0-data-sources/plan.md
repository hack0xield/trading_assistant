# Plan: B0 Data sources spike

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b0-data-sources` · Workflow: single-agent

## 1. Constraints

- 1.1 History comes only through the bridge's existing `bars` and `ticks` operations: no new bridge operation, no `MetaTrader5` import on the Linux side, one request at a time. — D-1, 7.1, `B0-mt5-bridge` D-1, D-9, ARCH-3.5
- 1.2 `bt mt5 depth` reads each symbol and timeframe from the newest end backwards in spans of `100,000 × bar length`. When a span returns no bars, it halves that span (keeping its end) until bars come back or the span is shorter than one bar, because a range that starts before the local history returns nothing. Clamp every start to 1971-01-01 UTC. Expect about 15–20 extra short requests per symbol and timeframe, about 250 per run; spec 8.2's "about 1 per 100,000 bars" leaves them out (founder, 2026-12-06: keep 8.2 as is). — AC-2, 6.1
- 1.3 Across spans, keep only each symbol's bar open times (ints or datetimes), never `Bar` objects: years of M1 for three symbols must fit the `app` container. — AC-3
- 1.4 The gap rule is pure code in `domain/market/depth.py` and takes the times as arguments. Reading and printing live in `adapters/mt5`, wiring in `entrypoints/cli.py`. No `Protocol`. — skill `onion-architecture`
- 1.5 How AC-3 is read (founder, 2026-12-06):
  - A break is `next open − previous open − bar length`. It is a gap when it is longer than 3 h and at least one other profile symbol has a bar of the same timeframe strictly between the two opens; otherwise it is a closure.
  - Before another symbol's first bar, no other symbol can have a bar inside the break, so it is a closure.
  - The longest gap is the largest such break, in hours with 1 decimal, or `-` when there is none.
- 1.6 Output: one line per profile symbol × timeframe (M1, M5, H1, H4, D1, in that order), with times as `YYYY-MM-DD HH:MM Kyiv`. The line shape is `<symbol> <tf>: <oldest> .. <newest>, <n> bars, <g> gaps, longest <h> h`, or `<symbol> <tf>: no bars`. Broker strings go through `clean`. Keep `format_kyiv`'s existing seconds format for `smoke` and `info` (`B0-mt5-bridge` AC-26). — AC-1, AC-4, AC-6, 9.2
- 1.7 Spike scripts, web pages and downloads stay outside the repo: scripts in the session's scratchpad, downloads in their own folder there. Read them as data and never run them. Only samples of at most 200 KB are committed, under `backtester/tests/data/sources/`. — 7.2, 9.1, AC-16
- 1.8 Parquet sizes (AC-9) are measured in a throwaway `docker compose --env-file deploy/targets/local.env run --rm -T app` container with `pyarrow` installed with `pip install --target /tmp/pa`. The project gets no dependency. Columns are `time_msc` int64, `bid` float64, `ask` float64. Record the size with snappy and with zstd (founder, 2026-12-06). — AC-9
- 1.9 Symbol properties for AC-15 come from the MT5 Python docs, plus one read-only `symbol_info()` read: a Wine Python script run through `docker exec backtester-mt5` only after `supervisorctl … status terminal` shows `RUNNING`. Otherwise `initialize()` would start a second terminal. No new bridge operation (founder, 2026-12-06). — AC-15, `B0-mt5-bridge` D-10, ARCH-3.1
- 1.10 The terminal's current sessions (AC-12) are read by the founder over VNC (founder, 2026-12-06). The implementer asks for them in one message with the steps in 2.6, and marks the step `[!]` if the founder is not there. — AC-12
- 1.11 History setting (AC-7): use the smallest value that reaches the broker's full depth, not "unlimited". Record the `mt5` container's memory (`docker stats --no-stream backtester-mt5`) before and after in `INSIGHTS.md` (founder, 2026-12-06). Run `bt mt5 depth` twice before and twice after, because a first read may come back short while the terminal downloads history. — AC-7, AC-8, D-5
- 1.12 Container work uses `deploy/targets/local.env` only. Never delete the `backtester_mt5-terminal` volume, and don't run `pytest -m mt5` on the whole suite (`tests/test_mt5_container.py` deletes the volume). Never print `docker compose config`. — `backtester/CLAUDE.md`, 3.10, `deploy-ops` 4.5
- 1.13 The guide is the spike's result (D-3), so the steps write it, not Finish (founder, 2026-12-06). It lives at `docs/guides/data-sources.md` and has six numbered sections in this order: `1. Price history`, `2. Ticks`, `3. Trading calendar`, `4. CME maintenance margins`, `5. Futures contract calendar`, `6. Instrument specs`. — AC-10, `docs/README.md` style

## 2. Steps

### 2.1 [ ] Gap rule and minute-precision Kyiv time
- Covers: AC-3, AC-6
- Files: `backtester/src/backtester/domain/market/depth.py` (new), `backtester/src/backtester/domain/market/broker.py` (change), `backtester/tests/test_depth.py` (new)
- Skills: onion-architecture
- Do:
  - `SeriesDepth(oldest, newest, count, gaps, longest_gap: timedelta | None)`.
  - `measure(times: dict[str, list[datetime]], bar: timedelta) -> dict[str, SeriesDepth | None]`, with the rule in 1.5. `None` means no bars.
  - `format_kyiv(utc, seconds=True)`: `seconds=False` gives `YYYY-MM-DD HH:MM Kyiv`.
  - Hand-computed cases:
    - A weekend shared by all symbols is a closure.
    - XAUUSD missing on a day when EURUSD trades is a gap.
    - A 2 h XAUUSD break is neither a gap nor a closure.
    - A break before the second symbol's first bar is a closure.
    - An H4 break of exactly 3 h beyond the bar length is not a gap; 3 h 1 min is.
- Check: `uv run pytest -q -x --tb=short tests/test_depth.py tests/test_bt_mt5.py && uv run lint-imports --no-cache`

### 2.2 [ ] `bt mt5 depth`
- Covers: AC-1, AC-2, AC-4, AC-5, AC-6
- Files: `backtester/src/backtester/adapters/mt5/depth.py` (new), `backtester/src/backtester/entrypoints/cli.py` (change), `backtester/tests/fake_mt5.py` (change), `backtester/tests/test_bt_mt5_depth.py` (new)
- Skills: onion-architecture
- Do:
  - `bar_times(mt5, symbol, tf, now) -> list[datetime]` reads backwards by 1.2.
  - `depth(mt5, profile, now, out) -> int` prints by 1.6.
  - `bt mt5 depth` subcommand, wired like `info`.
  - `FakeMt5` gets an opt-in `empty_before_history: bool = False`: when set, `copy_rates_range` returns `[]` if its start is before the symbol's first rate.
  - Tests run `cli.main` against the `bridge` fixture:
    - The oldest bar is found under the quirk.
    - No request spans more than 100,000 bars.
    - A symbol with no rates prints `no bars` and the others still print.
    - A closed port gives exit 1 with `MT5 bridge unavailable at …`.
- Check: `uv run pytest -q -x --tb=short tests/test_bt_mt5_depth.py tests/test_bt_mt5.py && uv run lint-imports --no-cache`

### 2.3 [ ] Deepen the terminal's history and measure it on `local`
- Covers: AC-7, AC-8
- Files: `backtester/mt5bridge/mt5ctl.py` (change, only if a setting is found), `backtester/tests/test_mt5ctl_history.py` (new, only if a setting is found), `backtester/INSIGHTS.md` (change)
- Skills: deploy-ops, engineering-insights
- Do:
  - Bring up `local` and build `app` (README commands).
  - Run `docker compose --env-file deploy/targets/local.env run --rm -T app bt mt5 depth` twice and note the container's memory.
  - Find the setting that limits served history. It is likely "Max bars in chart" (`[Charts]` `MaxBars` in the terminal config); confirm its name in the MT5 docs.
  - Test first that `startup_config` writes it, then add it to `startup_config`, redeploy, and run `depth` twice more.
  - Pick the value by 1.11.
  - Write the before and after depths per symbol and timeframe, with date, target and memory, to `INSIGHTS.md`.
  - If no setting deepens history, leave `mt5ctl.py` unchanged and record that.
- Check: `uv run pytest -q -x --tb=short tests/ -k mt5ctl && grep -F 'bt mt5 depth' INSIGHTS.md`

### 2.4 [ ] Measure tick history
- Covers: AC-9
- Files: `backtester/INSIGHTS.md` (change)
- Skills: engineering-insights
- Do:
  - Write a one-off script (1.7) that runs in the `app` container through `BridgeClient`.
  - Per profile symbol:
    - Probe 1-hour weekday windows backwards by month, then narrow down to the oldest tick that has both bid and ask.
    - Fetch the last full calendar month in ranges under 1,000,000 ticks and count it.
    - Write that month to Parquet and record its size by 1.8.
  - Record the facts with the method and date.
- Check: `grep -F 'oldest tick' INSIGHTS.md && grep -F 'Parquet' INSIGHTS.md`

### 2.5 [ ] Guide: the price history, ticks and instrument specs sections
- Covers: AC-10, AC-11, AC-15, AC-16
- Files: `docs/guides/data-sources.md` (new), `backtester/tests/test_data_sources_guide.py` (new)
- Skills: —
- Do:
  - Create the guide with the six sections of 1.13.
    - Sections 1 and 2: MT5 as the only source (D-1), the fetch steps (`bt mt5 depth`, the 2.4 method), and per symbol the range, the holes and the depth, citing the 2.3 and 2.4 `INSIGHTS.md` entries.
    - Section 6: D-2 plus the property list from 1.9.
    - Sections 3–5: one line each, `Pending: step 2.6` or `Pending: step 2.7`.
  - The test checks:
    - The six headings in order.
    - Every file under `tests/data/sources/` is at most 200 KB and named in the guide.
    - Every `tests/data/sources/…` path the guide names exists.
- Check: `uv run pytest -q -x --tb=short tests/test_data_sources_guide.py`

### 2.6 [ ] Guide: the trading calendar section
- Covers: AC-12, AC-17, AC-18
- Files: `docs/guides/data-sources.md` (change), `backtester/tests/data/sources/` (new files, only for a non-MT5 source chosen)
- Skills: —
- Do:
  - **Candidate 1, M1 inference.** A one-off script reuses `bar_times` and `measure` across the three symbols: the daily run of missing M1 bars, and days with no bars.
  - **Candidate 2, the terminal's schedule.** Ask the founder in one message with these steps:
    1. Locally run `vncviewer 127.0.0.1:5900`. On the server, first run `ssh -L 5900:127.0.0.1:5900 <server>`.
    2. In the terminal, press Ctrl+M (Market Watch).
    3. Right-click EURUSD, choose Specification, and scroll to Sessions.
    4. Copy the Quotes and Trade rows for Monday to Sunday, or send a screenshot.
    5. Repeat for GBPUSD and XAUUSD, then close the windows.
    6. Read only: don't press Algo Trading, don't trade, change no setting.
  - **Candidate 3, the broker's holiday notices.** Read MetaQuotes and MQL5 pages as data (1.7). Cite the MQL5 forum session reports as secondary sources.
  - For each candidate, record how far back it gives the break and the holidays, and on how many M1-covered days its break agrees with the M1 break.
  - Replace `Pending: step 2.6`.
- Check: `uv run pytest -q -x --tb=short tests/test_data_sources_guide.py && ! grep -qF 'Pending: step 2.6' ../docs/guides/data-sources.md`

### 2.7 [ ] Guide: the CME margins and futures contract calendar sections
- Covers: AC-13, AC-14, AC-16, AC-17, AC-18
- Files: `docs/guides/data-sources.md` (change), `backtester/tests/data/sources/` (new files)
- Skills: —
- Do:
  - **CME maintenance margins.** Fetch 6E, 6B and GC history with effective dates from CME's historical margins page, starting there (8.5). Record the time zone and time of day as given (6.6), and the earliest date set against the oldest H4 bar from 2.3.
  - **Futures contract calendar.** Expiry and last trading dates of 6E, 6B and GC over that range, plus GC's contract size and tick value.
  - **Samples.** Commit one sample per source by 1.7, in the source's own format, at most 200 KB.
  - **Manual or failed sources.** If CME needs a login or refuses automated fetches, ask the founder to download it and write those manual steps (AC-17). If nothing usable is found, write `none found` with the candidates and the block that needs the data (AC-18).
  - Replace `Pending: step 2.7`.
- Check: `uv run pytest -q -x --tb=short tests/test_data_sources_guide.py && ! grep -qF 'Pending: step' ../docs/guides/data-sources.md`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_bt_mt5_depth.py` (one line per symbol and timeframe, exit 0); on `local`, `bt mt5 depth` exits 0 (2.3)
- AC-2 — `uv run pytest -q tests/test_bt_mt5_depth.py` (oldest bar found under `empty_before_history`, no span over 100,000 bars)
- AC-3 — `uv run pytest -q tests/test_depth.py`
- AC-4 — `uv run pytest -q tests/test_bt_mt5_depth.py` (`<symbol> <tf>: no bars`, the next lines still printed)
- AC-5 — `uv run pytest -q tests/test_bt_mt5_depth.py` (closed port → exit 1, `MT5 bridge unavailable at`)
- AC-6 — `uv run pytest -q tests/test_depth.py tests/test_bt_mt5_depth.py` (`YYYY-MM-DD HH:MM Kyiv`, hours with 1 decimal)
- AC-7 — `uv run pytest -q tests/ -k mt5ctl`; read that `INSIGHTS.md` names the setting and value, or says none was found
- AC-8 — `grep -F 'bt mt5 depth' INSIGHTS.md`; read that the depth per symbol and timeframe has a date, the target, and before and after values
- AC-9 — `grep -F 'oldest tick' INSIGHTS.md`; read the oldest tick, one month's count and the Parquet sizes per symbol
- AC-10 — `uv run pytest -q tests/test_data_sources_guide.py`; read that each section has a source or `none found`, fetch steps, and range, holes and depth for EURUSD, GBPUSD and XAUUSD
- AC-11 — read that guide sections 1 and 2 name MT5 as the only source and cite the AC-8 and AC-9 entries
- AC-12 — read that guide section 3 covers the three candidates, each with how far back it goes and its agreement count
- AC-13 — read that guide section 4 gives 6E, 6B and GC margins with effective dates and the earliest date against the oldest H4 bar
- AC-14 — read that guide section 5 gives the expiry and last trading dates for 6E, 6B and GC, and GC's contract size and tick value
- AC-15 — read that guide section 6 states D-2 and which of the six properties MT5 provides
- AC-16 — `uv run pytest -q tests/test_data_sources_guide.py` (samples at most 200 KB, each named in the guide)
- AC-17 — read that each source needing a login or refusing automated fetches has manual steps in its section
- AC-18 — read that each `none found` section lists the candidates tried, why each failed, and the block that needs the data

## 4. Open findings

_None._
