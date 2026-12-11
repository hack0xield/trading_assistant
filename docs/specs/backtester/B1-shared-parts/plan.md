# Plan: B1 Shared parts: indicators, filters, sizing and exits, and `bt new-type`

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-shared-parts` · Workflow: single-agent · Chunks: 2.1–2.2 | 2.3 | 2.4–2.5 | 2.6 | 2.7–2.8

## 1. Constraints

- 1.1 Onion layers: SMA and ATR in `domain/indicators/`; the parts in a new package `domain/strategy/parts/` (`params.py`, `filters.py`, `sizing.py`, `exits.py`); the engine's context in `app/engine.py` only wires them; `bt new-type` in `entrypoints/`. Parts read the run only through the context; tests drive them through `run_engine` with synthetic bars, no `mock.patch` of internals — skill `onion-architecture`, ARCH-4.4
- 1.2 Golden results stay as they are: `sample_ma_cross` v1 and `margin_zone_e50` v2 on engine 4, with every part off and `risk` mode `fixed`; `ENGINE_VERSION` stays `"4"` and no golden result is rewritten (D-8, D-9). The shared SMA keeps the exact float order of `sample_ma_cross`'s running sums (add the new close, then subtract the leaving one) so its averages are bit-identical — `tests/golden.py`, `sample_ma_cross.py` `on_step`
- 1.3 With every part off, a step costs the type one early return per part: the volatility filter updates its ATR only when it is on, the exits read no bar when all four are off (spec 7.1)
- 1.4 Points: the favourable move (AC-20) and the ATR in points (AC-9) are compared rounded to 1 decimal, as trade points are (`B1-walking-skeleton` D-5); volumes round down to `volume_step` as `floor(v / step + 1e-9) × step`, rounded to 8 decimals (`broker.py` `_VOLUME_DIGITS`) — planner, 2026-12-11
- 1.5 One `entry blocked` signal per refused entry: session first, then volatility, then `size`. Its price is the step's close (the close of the lowest-timeframe bar closing at the step) for `sample_ma_cross`, and the crossing daily close for `margin_zone_e50` — planner, 2026-12-11
- 1.6 `risk` is one pydantic model, so every error prints as `risk: <message>` (AC-14); its JSON Schema is a hand-written `oneOf` of the three modes, each closed (`additionalProperties: false`), so `config_schema` and `bt run` still agree (`B1-strategy-sdk` AC-31); `record.json` stores only the mode's keys (`mode` and `volume`, `percent` or `money`), so `bt rerun` reads it back (AC-19) — planner, 2026-12-11
- 1.7 Exit parts keep their state per position, keyed by the position's `opened` time and side, and reset it when the position is gone; a `close` the strategy places stays open for the rest of `on_step` and fills at the next M1 open, so the time stop marks the position closed itself and the later parts skip it (AC-27) — `backtester/INSIGHTS.md` 2026-12-11 (`ctx.close()`)
- 1.8 A new `sample_ma_cross` parameter and the stored `risk.mode` change `record.json` and the type schema, which breaks `test_run_config`, `test_bt_run`, `test_run_backtest`, `test_api_strategy_types` and any test comparing a stored config (`grep -rln '"risk"' tests`); step 2.3 and 2.5 list and fix them — `backtester/INSIGHTS.md` 2026-12-09
- 1.9 Expected values come from the spec or a hand calculation written in the test (an SMA of 3 closes, an ATR of 3 bars with its first value at bar 4, a lot size `1000 / (0.0020 × 100000) = 5.0`, a partial close of 50 % of 0.03 lots = 0.01). A test over 0.2 s is marked `slow` — skill `onion-architecture` Testing
- 1.10 `implement` deploys only to `local`. Before the first `./deploy.sh local` of this branch (step 2.6), it times `./bt.sh local run strategies/sample_ma_cross/eurusd_m1.json --from 2021-01-01 --to 2025-12-31` twice on the image deployed now (warm cache) as the 7.1 baseline, then twice after the deploy; more than 10 % slower stops and asks the founder. The founder runs AC-42 on `server` after merge and deploy; the spec stays `in progress` after the Finish report until the founder reports it, then `implement` sets `done` and deletes this plan — founder, planning 2026-12-11

## 2. Steps

### 2.1 [x] Add the shared SMA and ATR and build `sample_ma_cross` on the SMA
- Covers: AC-1, AC-2, AC-3, AC-4
- Files: `src/backtester/domain/indicators/sma.py` (new), `src/backtester/domain/indicators/atr.py` (new), `src/backtester/domain/strategy/sample_ma_cross.py` (change), `tests/test_sma_atr.py` (new)
- Skills: onion-architecture
- Do: `Sma(n)`: `update(close: float) -> float | None`, `value: float | None`; a running sum over a `deque(maxlen=n)` in the order of 1.2. `Atr(n)`: `update(high, low, close) -> float | None`; the first bar sets only the previous close; from the second, true range `max(high, prev) − min(low, prev)`; a value once `n` true ranges exist, that is from bar `n + 1` (AC-2, D-5). `sample_ma_cross` keeps its behaviour, version 1, with two `Sma`. Tests: hand values for both; no value before `n` (SMA) and `n + 1` (ATR) bars; a gap up and a gap down use the previous close; after 10,000 updates each holds at most `n` values (AC-3).
- Check: `uv run pytest -q -x --tb=short tests/test_sma_atr.py tests/test_sample_ma_cross.py tests/test_golden.py`

### 2.2 [x] Add the part parameters and the session and volatility filters
- Covers: AC-5, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11, AC-12
- Files: `src/backtester/domain/strategy/parts/__init__.py` (new), `src/backtester/domain/strategy/parts/params.py` (new), `src/backtester/domain/strategy/parts/filters.py` (new), `tests/strategies.py` (change), `tests/test_parts_filters.py` (new)
- Skills: onion-architecture
- Do: `params.py`: mixins on `StrategyParams` that a type's `Params` inherits: `SessionParams` (`session: Literal["all", "asia", "london", "new_york", "london_new_york"] = "all"`), `VolatilityParams` (`atr_bars`, `min_atr_points`, `max_atr_points`, and a `model_validator` giving `min_atr_points must not be above max_atr_points`), `ExitParams` (`trail_points`, `trail_start_points`, `breakeven_at_points`, `breakeven_offset_points`, `partial_at_points`, `partial_percent`, `max_bars`); ranges, defaults and descriptions as AC-6, category `Filter` or `Exit`. `filters.py`: `EntryFilters(params)` with `on_step(ctx)` (feeds the ATR the lowest timeframe's newest bar, only when on) and `allows(ctx, price: float) -> bool` (AC-8–AC-11, 1.5; windows via `zoneinfo`, start included, end excluded). `tests/strategies.py` gains `PartsProbe`, a test type using every part (its `Params` inherits the three mixins) and entering on a scripted step, the interface steps 2.3 and 2.4 extend. Tests: each session's bounds in winter and summer (6.1, both DST edges of London and New York), `london_new_york` as the overlap; ATR in range, below, above, no value yet (AC-10); one signal per refusal with text `session` or `volatility`; `bt`'s config error text of AC-12 through `parse_config`; `config_schema(PartsProbe)` lists each part parameter with its category (AC-7).
- Check: `uv run pytest -q -x --tb=short tests/test_parts_filters.py`

### 2.3 [x] Add sizing modes, `size` and `volume_rules`
- Covers: AC-13, AC-14, AC-15, AC-16, AC-18, AC-19, AC-43, AC-44
- Files: `src/backtester/domain/strategy/parts/sizing.py` (new), `src/backtester/domain/strategy/config.py` (change), `src/backtester/domain/strategy/base.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/backtest.py` (change), `src/backtester/app/specs.py` (change), `tests/test_sizing.py` (new), `tests/test_run_config.py`, `tests/test_api_strategy_types.py`, `tests/test_bt_run.py`, `tests/test_run_backtest.py`, `tests/test_engine.py` (change)
- Skills: onion-architecture
- Do: `sizing.py`: `VolumeRules(contract_size, volume_min, volume_step)`, `Sizing(mode, volume, percent, money)`, `Size(volume: float | None, reason: str | None)`, `size(sizing, rules, balance, entry, stop: float | None) -> Size` (AC-15, AC-16; `stop` None or equal to `entry` → `no stop distance`). `config.py`: `Risk` with `mode` (default `fixed`), `volume`, `percent` (`gt=0, le=10`), `money` (`gt=0, le=1_000_000`), a validator for AC-14, the schema and dump of 1.6, `RunConfig.sizing()`. `Strategy` gains `sizes_by_risk: ClassVar[bool] = False`; `parse_config` refuses AC-18; `config_problem` gains keyword arguments `risk_mode: str` and `params: StrategyParams` (both types updated). `Context` gains `volume_rules` and `size(entry, stop)`; `run_engine` takes `sizing: Sizing` instead of `volume`, and `rules_at: Callable[[datetime], VolumeRules] | None`; `_Context._place` raises `volume is needed with risk mode <mode>` (AC-43); `backtest.py` passes `specs.volume_rules(row)` as of each step time. Tests: hand-sized lots for both modes and XAUUSD (6.10), round-down, below minimum, balance after a loss (6.9); every AC-14 case and AC-18 through `bt run` with exit 1 and no bridge request; schema and `bt run` agree on the risk cases; a stored `record.json` holds `risk.mode` and reruns (AC-19).
- Check: `uv run pytest -q -x --tb=short tests/test_sizing.py tests/test_run_config.py tests/test_api_strategy_types.py tests/test_engine.py tests/test_run_backtest.py tests/test_bt_run.py`

### 2.4 [x] Add the exit parts
- Covers: AC-20, AC-21, AC-22, AC-23, AC-24, AC-25, AC-26, AC-27, AC-28
- Files: `src/backtester/domain/strategy/parts/exits.py` (new), `tests/strategies.py` (change), `tests/test_parts_exits.py` (new)
- Skills: onion-architecture, python-testing-patterns
- Do: `Exits(params)` with `on_step(ctx) -> bool` (True when the time stop closed the position): reads the lowest timeframe's bars closed since its last step that open at or after `position.opened` (AC-20), keeps best price, bar count, partial-done and break-even-done per position (1.7), then acts in the order of AC-27 through `ctx.close` and `ctx.set_stops` only (AC-28), keeping the position's take profit. Trailing records `trailing stop` only on its first `set_stops` on the position; break-even acts at most once (AC-24, 6.5); `trail_start_points` 0 trails whatever the move (AC-25, 6.3); AC-26 compares with the current stop and the step's close. `PartsProbe` calls it first in `on_step`. Tests (hand values on synthetic M1 and H1 bars): each part alone; the order of AC-27 at one step; break-even then trailing at one step (6.4); a rejected stop (6.5); scale-in after a partial close (6.6); a fill at the last step (6.7); a weekend gap (6.8); partial below `volume_min` and a rest below it (AC-23). A hypothesis property over random bar paths: a long's stop loss never moves down and a short's never up, and no part sets a stop at or beyond the step's close.
- Check: `uv run pytest -q -x --tb=short tests/test_parts_exits.py`

### 2.5 [x] Build `sample_ma_cross` from every part
- Covers: AC-7, AC-17, AC-29, AC-30, AC-31, AC-32
- Files: `src/backtester/domain/strategy/sample_ma_cross.py` (change), `tests/test_sample_ma_cross.py`, `tests/test_api_strategy_types.py`, `tests/test_run_config.py`, `tests/test_bt_run.py`, `tests/test_run_backtest.py` (change)
- Skills: onion-architecture
- Do: `SampleMaCrossParams` inherits the three mixins; `sizes_by_risk = True`; `config_problem` refuses `percent` or `money` with `stop_points` 0 (AC-31); version stays 1. Each step: `filters.on_step`, then `exits.on_step`; a position the time stop closed counts as gone for the cross. On a cross: close an opposite position as before (AC-30), then `filters.allows(ctx, close)`, then `ctx.size(close, sl)` (AC-32) and the order with that volume, or `entry blocked` with the reason (AC-17). Fix the tests of 1.8 for the new parameters and `risk.mode`. Tests: a refused cross still closes the opposite position; a cross sized by `percent`; `size` refusing; the golden case unchanged.
- Check: `uv run pytest -q -x --tb=short tests/test_sample_ma_cross.py tests/test_api_strategy_types.py tests/test_run_config.py tests/test_bt_run.py tests/test_run_backtest.py tests/test_golden.py`

### 2.6 [x] Size `margin_zone_e50` by risk, add the configs and run them on local
- Covers: AC-17, AC-33, AC-34, AC-35, AC-36, AC-42
- Files: `src/backtester/domain/strategy/margin_zone_e50/strategy.py` (change), `tests/test_mz_e50_strategy.py` (change), `strategies/margin_zone_e50/eurusd_c_money.json`, `gbpusd_c_money.json`, `xauusd_c_money.json` (new), `strategies/sample_ma_cross/eurusd_h1_parts.json` (new), `tests/test_mz_e50_configs.py`, `tests/test_sample_config.py` (change)
- Skills: onion-architecture
- Do: `sizes_by_risk = True`; `config_problem` refuses `percent` or `money` with `chain` true (AC-35); `_place` of a regular entry calls `ctx.size(close, round(2 × close − mz100, digits))` with the crossing close, or records `entry blocked` with the reason (AC-17, AC-34); chain children keep the default volume (chain is off under these modes); version stays 2. Configs: each `_c_money` is its `_c` with `risk` `{"mode": "money", "money": 1000}`; the config test covers fifteen files. `eurusd_h1_parts.json` is `eurusd_h1.json` with every part on and `risk` `{"mode": "percent", "percent": 1}`, values picked by runs over 2025 on `local`. Then on `local`, per 1.10: the baseline timing, `./deploy.sh local`, `./bt.sh local run strategies/sample_ma_cross/eurusd_h1_parts.json --from 2025-01-01 --to 2025-12-31` (exit 0, a run link, each of `entry blocked`, `time stop`, `partial close`, `break-even`, `trailing stop` in `signals.parquet`), `./bt.sh local run strategies/margin_zone_e50/eurusd_c_money.json` (exit 0, a run link), the 7.1 timing. No value set reaching all five signals stops and asks the founder.
- Check: `uv run pytest -q -x --tb=short tests/test_mz_e50_strategy.py tests/test_mz_e50_configs.py tests/test_sample_config.py tests/test_strategy_configs.py tests/test_golden.py`

### 2.7 [x] Add `bt new-type`
- Covers: AC-37, AC-38, AC-39, AC-40
- Files: `src/backtester/entrypoints/new_type.py` (new), `src/backtester/entrypoints/cli.py` (change), `src/backtester/domain/strategy/registry.py` (change), `templates/strategy_type.py.tmpl` (new), `tests/test_new_type.py` (new)
- Skills: onion-architecture
- Do: `registry.py` gets one import line and one `REGISTERED` line per type (trailing comma). `new_type(name: str, root: Path) -> str` (the golden command) writes `src/backtester/domain/strategy/<name>.py` from the template (`string.Template`, `$type_id`, `$class_name`: a type with version 1 built from `Sma`, the session filter, sizing and the exits, every part off, `sizes_by_risk`), inserts the import in sorted place and the class in `REGISTERED`, writes `strategies/<name>/example.json` (`eurusd_h1.json` with the new type) and `tests/golden/<name>/case/` (`m1.parquet` and `broker.json` copied from `sample_ma_cross`'s case, `config.json` with the new type), and prints `uv run python tests/golden.py write <name>`. Checks before any write: the name (AC-39, `invalid type name: <name>`), an existing type id or any target path (`type <name> exists`), a source checkout: `parents[2]` of the module is `src` and the root holds `pyproject.toml` and `tests/golden/` (AC-40). Tests: each refusal writes nothing; files and registry text in a minimal tmp layout. A `slow` test copies `src`, `tests`, `templates`, `strategies`, `brokers`, `datasets`, `pyproject.toml` and `uv.lock` to tmp, runs `bt new-type demo_type` and the printed command, then `ruff check`, `ruff format --check`, `lint-imports` and `pytest tests/test_strategy_types.py tests/test_golden.py tests/test_strategy_configs.py tests/test_api_strategy_types.py` there with `PYTHONPATH` on the copy's `src` (`backtester/CLAUDE.md` Gotchas); the golden write runs the type as `bt run` does (AC-38).
- Check: `uv run pytest -q -x --tb=short tests/test_new_type.py`

### 2.8 [x] Write the `strategy-type` skill
- Covers: AC-41
- Files: `../.claude/skills/strategy-type/SKILL.md` (new), `../.claude/skills/README.md` (change)
- Skills: onion-architecture
- Do: frontmatter `name: strategy-type` and a description saying when it applies (adding or changing a strategy type in `backtester`). Body, short numbered rules: run `uv run bt new-type <name>` and the printed golden command; the catalogue of shared parts (SMA, ATR, ZigZag, the session and volatility filters, `size` and `volume_rules`, the four exits) with their modules and parameters; build from parts and never copy an indicator into a type; every parameter has a description, a category and a range; raise `version` and write the golden result when results change; commit configs under `strategies/<type>/`. Add its row to the README's "Project rules" table.
- Check: `grep -F "uv run bt new-type" ../.claude/skills/strategy-type/SKILL.md && grep -F "[strategy-type](strategy-type/SKILL.md)" ../.claude/skills/README.md`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_sma_atr.py`
- AC-2 — `uv run pytest -q tests/test_sma_atr.py`
- AC-3 — `uv run pytest -q tests/test_sma_atr.py`
- AC-4 — `uv run pytest -q tests/test_sample_ma_cross.py tests/test_golden.py`
- AC-5 — `uv run pytest -q tests/test_parts_filters.py tests/test_api_strategy_types.py`
- AC-6 — `uv run pytest -q tests/test_parts_filters.py tests/test_api_strategy_types.py`
- AC-7 — `uv run pytest -q tests/test_parts_filters.py tests/test_api_strategy_types.py`
- AC-8 — `uv run pytest -q tests/test_parts_filters.py`
- AC-9 — `uv run pytest -q tests/test_parts_filters.py`
- AC-10 — `uv run pytest -q tests/test_parts_filters.py`
- AC-11 — `uv run pytest -q tests/test_parts_filters.py`
- AC-12 — `uv run pytest -q tests/test_parts_filters.py`
- AC-13 — `uv run pytest -q tests/test_run_config.py tests/test_api_strategy_types.py`
- AC-14 — `uv run pytest -q tests/test_run_config.py tests/test_bt_run.py`
- AC-15 — `uv run pytest -q tests/test_sizing.py tests/test_engine.py`
- AC-16 — `uv run pytest -q tests/test_sizing.py`
- AC-17 — `uv run pytest -q tests/test_sample_ma_cross.py tests/test_mz_e50_strategy.py`
- AC-18 — `uv run pytest -q tests/test_run_config.py tests/test_bt_run.py`
- AC-19 — `uv run pytest -q tests/test_run_backtest.py`
- AC-20 — `uv run pytest -q tests/test_parts_exits.py`
- AC-21 — `uv run pytest -q tests/test_parts_exits.py`
- AC-22 — `uv run pytest -q tests/test_parts_exits.py`
- AC-23 — `uv run pytest -q tests/test_parts_exits.py`
- AC-24 — `uv run pytest -q tests/test_parts_exits.py`
- AC-25 — `uv run pytest -q tests/test_parts_exits.py`
- AC-26 — `uv run pytest -q tests/test_parts_exits.py`
- AC-27 — `uv run pytest -q tests/test_parts_exits.py`
- AC-28 — the reviewer reads that `parts/exits.py` imports no broker and acts only through `ctx.close` and `ctx.set_stops`; `uv run pytest -q tests/test_parts_exits.py` runs it through the context
- AC-29 — `uv run pytest -q tests/test_sample_ma_cross.py tests/test_api_strategy_types.py tests/test_golden.py`
- AC-30 — `uv run pytest -q tests/test_sample_ma_cross.py`
- AC-31 — `uv run pytest -q tests/test_sample_ma_cross.py tests/test_run_config.py`
- AC-32 — `uv run pytest -q tests/test_sample_ma_cross.py`
- AC-33 — `uv run pytest -q tests/test_sample_config.py tests/test_strategy_configs.py`; the five signals in the `local` run of step 2.6, reported by `implement`
- AC-34 — `uv run pytest -q tests/test_mz_e50_strategy.py tests/test_golden.py`
- AC-35 — `uv run pytest -q tests/test_mz_e50_strategy.py`
- AC-36 — `uv run pytest -q tests/test_mz_e50_configs.py`
- AC-37 — `uv run pytest -q tests/test_new_type.py`
- AC-38 — `uv run pytest -q tests/test_new_type.py`
- AC-39 — `uv run pytest -q tests/test_new_type.py`
- AC-40 — `uv run pytest -q tests/test_new_type.py`
- AC-41 — `grep -F "never copy" ../.claude/skills/strategy-type/SKILL.md`
- AC-42 — server, by the founder after merge and deploy: `./bt.sh server run strategies/sample_ma_cross/eurusd_h1_parts.json --from 2025-01-01 --to 2025-12-31` and `./bt.sh server run strategies/margin_zone_e50/eurusd_c_money.json` exit 0 and print their run links; `implement` shows the same on `local` in step 2.6
- AC-43 — `uv run pytest -q tests/test_engine.py`
- AC-44 — `uv run pytest -q tests/test_sizing.py tests/test_engine.py`

## 4. Open findings

- [x] R1.1 correctness: `ctx.size()` raises `this run has no volume rules` in `fixed` mode, so `tests/e2e_app.py` (Playwright `webServer`, no `rules_at`) fails at the first `sample_ma_cross` cross — `app/engine.py` `_Context.size`, `tests/e2e_app.py:117`
- [x] R1.2 correctness: before the first lowest-timeframe bar opening at or after the fill has closed, the best price is ±inf and trailing from 0 calls `set_stops(±inf)`, failing the run; no exit test steps above M1 — `parts/exits.py:90-93, 103, 158-162`
- [x] R1.3 correctness: `bt new-type` accepts names that break the checkout: Python keywords (`break`), a name whose module path is a package (`parts`), a name whose class name clashes with an existing class (`sample_ma_cross_`) — `entrypoints/new_type.py:31-41, 70-75`
- [-] R1.4 scope: `tests/test_bt_data.py:296` expected command set gains `new-type` outside every step's `Files` — rejected: expected-value fallout of AC-37's new command, made by the main session (implement Chunks 3); the test fails without it
- [-] R1.5 scope: `tests/test_strategy_configs.py:71` expected params changed outside every step's `Files` — rejected: expected-value fallout of the new parameters, the case plan 1.8 names ("any test comparing a stored config"), made by the main session (implement Chunks 3)
- [x] R2.1 correctness: `bt new-type` accepts a name whose class name clashes with a name the template imports or binds (`sma` → `Sma`, `exits` → `Exits`, `entry_filters`, `context`, `field`…), which breaks AC-38 (F811, wrong class built) — `entrypoints/new_type.py:41,70`, `templates/strategy_type.py.tmpl`
- [x] R2.2 requirement: `risk` keys sent as JSON `null` (`"volume": null` with `percent`, `"percent": null` under `money`) pass `bt run` though AC-14 refuses a key the mode does not take, and the `oneOf` schema refuses them (plan 1.6) — `domain/strategy/config.py:183`
- [x] R3.1 correctness: `bt new-type true` (`false`, `none`) passes the name check, then `ast.parse` of `class True(Strategy)` raises `SyntaxError` and `bt` exits with a traceback, not AC-39's message — `entrypoints/new_type.py:34,41,48,80`
- [x] R4.1 correctness: the type `bt new-type` writes fails `ruff check` (E501) for names longer than `demo_type`, since `$type_id` and `${class_name}` sit in lines near 100 characters, so AC-38 holds only for short names; and `test_new_type.py` checks `demo_type` against the real registry, so `./check.sh` fails after `bt new-type demo_type` — `templates/strategy_type.py.tmpl:1,68,89`, `tests/test_new_type.py:50` (found by the main session in a tmp copy: `bt new-type breakout_h1` → `E501 … breakout_h1.py:68:101`)
