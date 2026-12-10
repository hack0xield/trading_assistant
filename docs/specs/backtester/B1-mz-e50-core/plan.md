# Plan: B1 Margin Zone E50 core: MT5 ZigZag, margin zones, E50 entry, exits, CME margins, runs A–C

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-mz-e50-core` · Workflow: single-agent · Chunks: 2.1–2.3 | 2.4 | 2.5–2.6 | 2.7

## 1. Constraints

- 1.1 Onion layers: the ZigZag, the daily close and the type's rules are pure `domain` code (no file, clock, env or `pypdf`); `pypdf` is called only in `adapters/`; wiring only in `entrypoints/` — skill `onion-architecture`, ARCH-4.1–4.3
- 1.2 No look-ahead: the strategy reads only its context (closed bars, datasets as of the step time); a zone version known at a step is never used by a daily close known at that step or earlier — AC-17, AC-24, ARCH-7.5
- 1.3 The ZigZag is a reimplementation of MetaQuotes' `Examples\ZigZag`, read from the local terminal with `docker exec backtester-mt5 cat '/home/mt5/.wine/drive_c/Program Files/MetaTrader 5/MQL5/Indicators/Examples/ZigZag.mq5' | iconv -f UTF-16 -t UTF-8`; its code is never committed or quoted in the repo — spec 9.4, `backtester/INSIGHTS.md` 2026-12-10
- 1.4 Expected values come from the spec (source §10 through AC-41, AC-37, AC-36's 17:00 Chicago rule) or hand calculations on short series; the ZigZag's incremental result is checked against its full recalculation (AC-1). No `mock.patch` of internals; in-memory datasets at the context — skill `onion-architecture` Testing
- 1.5 A test over 0.2 s is marked `slow` (the hypothesis ZigZag test, the golden run, the AC-42 cut test); the fast tier stays within 30 s — skill `onion-architecture` Testing, `backtester/CLAUDE.md`
- 1.6 `ENGINE_VERSION` stays `"4"`: the context gains properties but no fill or metric changes, so `tests/golden/sample_ma_cross/v1/engine-4/` still matches; the new type's result goes in `tests/golden/margin_zone_e50/v1/engine-4/`, written once — `tests/golden.py`, `backtester/INSIGHTS.md` 2026-12-09 golden entry
- 1.7 A config check that must come before any bridge request is asserted with `bridge_ops(bridge) == []` — `tests/test_bt_run.py:148`, `backtester/INSIGHTS.md` 2026-12-07
- 1.8 Times: server days through the profile's `server_time`, the rollover through its `daily_close` (`America/New_York`), stored times UTC — ARCH-7.6, D-2
- 1.9 PDF text is data: each line matched against one strict pattern, anything else skipped, file names printed through `clean` — spec 9.1
- 1.10 implement deploys only to `local`. AC-43, AC-44, the server import of `cme_margins` and 7.1's server measurement are run by the founder after deploy; implement runs the same commands on `local` (step 2.7). It stops and asks the founder when the local 6-year run C peaks above 2.4 GiB (server 3.3 GiB, `backtester/INSIGHTS.md` 2026-12-09) — founder, planning 2026-12-10
- 1.11 Founder's check (D-1, 7.4): the 6-year run C has about 2.2 M M1 bars, over the chart's 200,000-bar cap (`src/backtester/entrypoints/api_runs.py:21`), and the chart draws only `used` line values. So implement also stores a short local run C of at most 200,000 M1 bars, gives its link, and lists the final `ZigZag` points (time in Kyiv and UTC, price) of the months to compare from `elements.parquet`. The spec stays `in progress` after the Finish report until the founder confirms the ZigZag and the server run; only then does implement set `done` and delete this plan — spec 2.5, 7.4

## 2. Steps

### 2.1 [x] Build MT5's ZigZag as a shared indicator
- Covers: AC-1, AC-2, AC-3, AC-4
- Files: `src/backtester/domain/indicators/__init__.py` (new), `src/backtester/domain/indicators/zigzag.py` (new), `tests/test_zigzag.py` (new)
- Skills: onion-architecture, python-testing-patterns
- Do: `Point(index: int, price: float, kind: Literal["high", "low"])`; `zigzag_points(highs, lows, depth, deviation, backstep) -> list[Point]`, oldest first: MT5's full recalculation (`prev_calculated = 0`), `deviation` as a price (points × the instrument's point), nothing under 100 bars. `ZigZag(depth, deviation, backstep)`: `update(high, low)` once per closed bar, recalculating only from an earlier point on, as MT5 does, so it reads at most `depth + backstep` bars plus the recalculated span (7.1); `points -> list[Point]`; `candidate -> Point | None`, the newest point, None under 100 bars or with no point. Tests: hand-made series for the first extremum, a new swing, a strictly more extreme mark, an equal extreme that changes nothing, backstep removal, an outside bar (6.12), 99 vs 100 bars; a hypothesis test (`slow`): random walks of 100–400 bars, after every bar `points` equals `zigzag_points` of the bars so far, and the bars read per update stay within the bound.
- Check: `uv run pytest -q -x --tb=short tests/test_zigzag.py`

### 2.2 [x] Add the broker's daily close
- Covers: AC-7, AC-8, AC-9, AC-10
- Files: `src/backtester/domain/market/broker.py` (change), `brokers/metaquotes-demo.json` (change), `src/backtester/domain/market/daily_close.py` (new), `tests/test_broker_profile.py` (change), `tests/test_daily_close.py` (new)
- Skills: onion-architecture
- Do: `DailyClose(BaseModel, frozen, extra="forbid")` with `zone` (IANA, checked as `ServerTimeRule` does) and `time` (`HH:MM`); `BrokerProfile.daily_close: DailyClose | None = None`; the profile file gets `{"zone": "America/New_York", "time": "17:00"}`. `t_roll(rule, daily_close, day: date) -> datetime` (UTC): the one instant in `(D 00:00, D+1 00:00]` server time. `DailyCloses(rule, daily_close)`, called once per step with `step(time, m1: Sequence[Bar], status: str | None) -> list[Close]` (`m1` the M1 bars closed at this step, `status` the `trading_calendar` status of the step's server day); `Close(day, known: datetime, price: float | None, valid: bool, consecutive: bool)` for each day whose `T_roll` passed since the last step and that was seen at a step; `consecutive` per AC-10 (no day seen `open` between). Tests: a normal week (T_roll 00:00 server), the gap week 2026-10-26 (23:00 server), New York's fall-back (6.13), an XAUUSD break over T_roll (6.1), a last bar 121 vs 120 min before T_roll (AC-9), a `closed` and an `unknown` day (AC-9, 6.2), Friday → Monday (6.6), an open day with an invalid close between two valid ones (AC-10); the profile without `daily_close` loads; a bad zone and `25:00` are refused (9.3).
- Check: `uv run pytest -q -x --tb=short tests/test_daily_close.py tests/test_broker_profile.py`

### 2.3 [x] Write the zone, crossing and exit rules
- Covers: AC-12, AC-13, AC-14, AC-17, AC-18, AC-19, AC-21, AC-23, AC-25, AC-26, AC-27, AC-41
- Files: `src/backtester/domain/strategy/margin_zone_e50/__init__.py` (new), `src/backtester/domain/strategy/margin_zone_e50/rules.py` (new), `tests/test_mz_e50_rules.py` (new)
- Skills: onion-architecture
- Do: pure, no context. `PRODUCTS = {"EURUSD": ("EC", 125_000), "GBPUSD": ("BP", 62_500), "XAUUSD": ("GC", 100)}`; `zone(version: int, point: Point, mm: float | None, unit: float, known: datetime) -> ZoneVersion | None` with `direction`, `mz0`, `mz50`, `mz100`, `e50`, unrounded, None without a margin (AC-12–AC-14); `stops(entry, zone, take_profit, digits) -> tuple[float, float]` (AC-21); `cross(prev: Close, cur: Close, zone) -> Literal["true cross", "false cross"] | None` (AC-17, 6.4, 6.5); `EntryGate`: flat, nothing pending, zone version unused, both closes known after the last exit (AC-18, AC-19), a filled entry keeps its zone's levels (AC-23); `EarlyExit(origin_e50, direction, filled: datetime).on_close(close) -> Literal["warning", "early exit", "warning reset"] | None` (AC-25–AC-27, a reset close may warn again). Tests: source §10 SHORT and LONG numbers and close sequences (AC-41); `mz0` vs `mz100` give the same stop (§13.2); a close equal to E50; a close known before the zone or before the exit; no margin.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_rules.py`

### 2.4 [x] Extend the strategy SDK for the rollover and type config rules
- Covers: —
- Files: `src/backtester/domain/strategy/base.py` (change), `src/backtester/domain/strategy/config.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/backtest.py` (change), `tests/strategies.py` (change), `tests/test_run_config.py` (change), `tests/test_engine.py` (change), `tests/test_run_backtest.py` (change)
- Skills: onion-architecture
- Do: D-10. `Context.server_time -> ServerTimeRule | None` and `Context.daily_close -> DailyClose | None`, also in `setup`; `run_engine(..., daily_close: DailyClose | None = None)` beside `rule`. `Strategy.required_timeframes: ClassVar[tuple[Timeframe, ...]] = ()`: when set, `config_model` accepts exactly those timeframes in any order, any other list gives `<type> needs timeframes M1 and H4` (names joined by `, ` and ` and `), and the JSON Schema lists them as an `enum` with `minItems` = `maxItems`. `Strategy.config_problem(cls, instruments: list[str], datasets: list[str]) -> tuple[str, str] | None` (field, message), run at the end of `parse_config` as a `ConfigError`. `Strategy.needs_daily_close: ClassVar[bool] = False`, checked in `run_backtest` right after `_profile`: `RunError("broker profile <id> has no daily_close")`; `run_backtest` passes `profile.daily_close`. Test types in `tests/strategies.py` prove each hook.
- Check: `uv run pytest -q -x --tb=short tests/test_run_config.py tests/test_engine.py tests/test_run_backtest.py`

### 2.5 [x] Build the `margin_zone_e50` type
- Covers: AC-5, AC-6, AC-11, AC-15, AC-16, AC-20, AC-22, AC-24, AC-28, AC-29, AC-30, AC-31, AC-32, AC-33, AC-42
- Files: `src/backtester/domain/strategy/margin_zone_e50/strategy.py` (new), `src/backtester/domain/strategy/registry.py` (change), `tests/test_mz_e50_strategy.py` (new), `tests/test_bt_run.py` (change), `tests/test_api_strategy_types.py` (change), `tests/test_strategy_types.py` (change)
- Skills: onion-architecture
- Do: `MarginZoneE50(Strategy)`: `type_id = "margin_zone_e50"`, `version = 1`, `timeframe_count = (2, 2)`, `required_timeframes = (M1, H4)`, `needs_daily_close = True`, `config_problem` for AC-31 and AC-32; params of AC-29; elements `ZigZag`, `E50`, `MZ0`, `MZ100` (`line`), `Margin zone` (`zone`), `Daily close` (`marker`). `on_step` order: (1) a new fill → `set_stops` (AC-21); a rejection (the position's `sl` unchanged) → `close` and `invalid trade geometry` (AC-22); (2) each valid daily close → its marker (AC-11), the early exit where `early_exit` (AC-25–AC-28); (3) crossing and entry against the zone known before the step, `sell`/`buy` with `tp` = MZ0 rounded (AC-17–AC-20); (4) on an H4 close: `ZigZag` update, a new candidate version → `record("ZigZag")` and `revise` for moved or removed points (AC-5, AC-6), a zone version with the margin of `cme_margins` at that step (AC-12–AC-15), then the lines and the zone (AC-16). The calendar status comes from `ctx.dataset("trading_calendar").row(symbol)`. `test_api_strategy_types.py:51` and `:270` assume one type. Engine-level tests on sparse synthetic M1 series (a bar every 30 min, ~120 H4 bars) with in-memory `cme_margins` and `trading_calendar` rows: entry, TP, SL, early exit, `invalid_stops` (AC-20), invalid geometry, `early_exit` false, the same-step order of AC-24; AC-42 (`slow`): the scenario cut at several step times gives the same orders, signals and used values up to each cut, leaving out the cut run's end-of-run close. `bt run` tests: AC-30–AC-33's messages with `bridge_ops(bridge) == []`.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_strategy.py tests/test_bt_run.py tests/test_api_strategy_types.py tests/test_strategy_types.py`

### 2.6 [x] Add the nine configs and the golden case
- Covers: AC-34, AC-40
- Files: `strategies/margin_zone_e50/eurusd_a.json`, `eurusd_b.json`, `eurusd_c.json`, `gbpusd_a.json`, `gbpusd_b.json`, `gbpusd_c.json`, `xauusd_a.json`, `xauusd_b.json`, `xauusd_c.json` (new), `tests/test_mz_e50_configs.py` (new), `tests/golden.py` (change), `tests/test_golden.py` (change), `tests/golden/margin_zone_e50/case/m1.parquet`, `broker.json`, `config.json` (new), `tests/golden/margin_zone_e50/v1/engine-4/trades.json`, `metrics.json` (new, by the write command)
- Skills: onion-architecture
- Do: each symbol's 2025 median M1 spread from the local price cache (volume `backtester_price-cache`) becomes `min_spread_points` with `spread_points: "bar"`. The harness takes the period from the case's `config.json` (`period`), the UTC months its server days touch from `m1.parquet` (still at most 2 MB), and imports a `global` dataset under scope `global`. The case: at most 3 months of real EURUSD M1 bars from the local cache that give at least one trade; `instrument_specs` and `trading_calendar` rows from the local datasets volume; `cme_margins` EC rows from guide 4.5, `valid_from` at 17:00 America/Chicago (D-4). Then `uv run python tests/golden.py write margin_zone_e50`. `tests/test_mz_e50_configs.py` checks the nine files' params, volume, period, datasets and the shared costs per symbol.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_configs.py tests/test_golden.py`

### 2.7 [x] Convert CME margins and run C end to end on local
- Covers: AC-35, AC-36, AC-37, AC-38, AC-39, AC-43, AC-44
- Files: `datasets/cme_margins.json` (new), `src/backtester/domain/refdata/cme_margins.py` (new), `src/backtester/adapters/sources/__init__.py` (new), `src/backtester/adapters/sources/cme_pdf.py` (new), `src/backtester/entrypoints/cli_data.py` (change), `pyproject.toml` (change), `uv.lock` (change), `tests/test_cme_margins.py` (new)
- Skills: onion-architecture, uv
- Do: `pypdf==7.3.1` (D-6). `pdf_lines(path) -> list[str]` (adapter); `margin_rows(lines) -> list[dict]` matching `^(\d{4}-\d{2}-\d{2}) .+ (\d+) (EC|BP|GC)-01$`, `valid_from` 17:00 America/Chicago as UTC; identical duplicates collapse, conflicting ones stay for the import to refuse; sorted by product, then `valid_from`; `bt data convert cme-margins <pdf>…` prints the CSV only after every file gave a row, else exits 1 with `<file>: no CME margin rows found`. Tests: CDT and CST dates (2020-09-30 → `22:00:00Z`, a January date → `23:00:00Z`), skipped rows, the sample PDF (AC-37), a blank PDF written with `pypdf` (AC-38), the CSV fed in-process to `bt data import cme_margins -` (AC-39), the definition (AC-35). Then on `local` after `./deploy.sh local`: convert the three files in `data/sources/cme/margins/` into `./bt.sh local data import cme_margins -`; `./bt.sh local run strategies/margin_zone_e50/eurusd_c.json` with its peak RSS measured (1.10); `./bt.sh local rerun <run_id>` and compare both `metrics.json`; a short run C for the founder's link (1.11).
- Check: `uv run pytest -q -x --tb=short tests/test_cme_margins.py`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_zigzag.py`
- AC-2 — `uv run pytest -q tests/test_zigzag.py`
- AC-3 — `uv run pytest -q tests/test_zigzag.py`
- AC-4 — `uv run pytest -q tests/test_zigzag.py`
- AC-5 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-6 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-7 — `uv run pytest -q tests/test_broker_profile.py tests/test_daily_close.py`
- AC-8 — `uv run pytest -q tests/test_daily_close.py`
- AC-9 — `uv run pytest -q tests/test_daily_close.py`
- AC-10 — `uv run pytest -q tests/test_daily_close.py`
- AC-11 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-12 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-13 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-14 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-15 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-16 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-17 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-18 — `uv run pytest -q tests/test_mz_e50_rules.py tests/test_mz_e50_strategy.py`
- AC-19 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-20 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-21 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-22 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-23 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-24 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-25 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-26 — `uv run pytest -q tests/test_mz_e50_rules.py tests/test_mz_e50_strategy.py`
- AC-27 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-28 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-29 — `uv run pytest -q tests/test_mz_e50_strategy.py tests/test_api_strategy_types.py`
- AC-30 — `uv run pytest -q tests/test_bt_run.py tests/test_run_config.py`
- AC-31 — `uv run pytest -q tests/test_bt_run.py`
- AC-32 — `uv run pytest -q tests/test_bt_run.py`
- AC-33 — `uv run pytest -q tests/test_bt_run.py`
- AC-34 — `uv run pytest -q tests/test_mz_e50_configs.py tests/test_strategy_configs.py`
- AC-35 — `uv run pytest -q tests/test_cme_margins.py`
- AC-36 — `uv run pytest -q tests/test_cme_margins.py`
- AC-37 — `uv run pytest -q tests/test_cme_margins.py`
- AC-38 — `uv run pytest -q tests/test_cme_margins.py`
- AC-39 — `uv run pytest -q tests/test_cme_margins.py`
- AC-40 — `uv run pytest -q tests/test_golden.py`
- AC-41 — `uv run pytest -q tests/test_mz_e50_rules.py`
- AC-42 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-43 — server, by the founder after deploy: import `cme_margins`, then `./bt.sh server run strategies/margin_zone_e50/eurusd_c.json` exits 0 with at least one trade and its `record.json` names the `cme_margins` and `trading_calendar` versions; implement shows the same on `local` in step 2.7 and reports the peak RSS
- AC-44 — server, by the founder after deploy: `./bt.sh server rerun <run_id>` gives an equal `metrics.json`; implement shows the same on `local` in step 2.7

## 4. Open findings

- [x] R1.1 test gap: no test asserts AC-29's param names, types, ranges, defaults and categories — `tests/test_mz_e50_strategy.py`, `src/backtester/domain/strategy/margin_zone_e50/strategy.py:40-71`
- [!] R1.2 spec: AC-19 blocks an entry only for a close known *before* the last exit; the code also blocks a close known *at* the exit time (source §8.4, §9), which happens when an early exit fills at its confirming close — `src/backtester/domain/strategy/margin_zone_e50/rules.py:117`, `tests/test_mz_e50_rules.py:153-158` — founder 2026-12-10: AC-19 to read "at or before the last exit" (code already does); waits on spec-creator
- [-] R1.3 scope: `tests/test_bt_data.py` is in no step's `Files`; its exact set of `bt data` commands gained `convert` — `tests/test_bt_data.py:305` — rejected: the forced consequence of step 2.7's new `bt data convert` subcommand (AC-36); the test's intent (no command changes a version) holds, and implement may not edit plan `Files`
- [x] R2.1 requirement: a duplicate or empty timeframe list (`[M1, M1]`, `[H4, H4]`, `[M1, H4, H4]`, `[]`) gives the generic timeframe message, not AC-30's `margin_zone_e50 needs timeframes M1 and H4` — `src/backtester/domain/strategy/config.py:223-310`
