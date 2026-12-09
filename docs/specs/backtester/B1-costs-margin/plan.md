# Plan: B1 Costs and margin: spread, commission, slippage, swaps, margin check

- Spec: [spec.md](spec.md) · Project: backtester · Branch: `feature/b1-costs-margin` · Workflow: single-agent · Chunks: 2.1 | 2.2–2.3 | 2.4–2.6 | 2.7–2.8

## 1. Constraints

- 1.1 The cost and margin rules are pure code in `domain/execution/` (`costs.py`, `broker.py`). The broker gets the `instrument_specs` terms through a `terms_at(t)` callable, which `app/backtest.py` builds from the as-of view. `domain` does no I/O and reads no clock. — skill `onion-architecture`, ARCH-4.1, ARCH-7.4
- 1.2 Without `terms_at`, `Broker` and `run_engine` charge no swap and check no margin, and every new cost setting defaults to 0. So the hand-computed numbers in `tests/test_broker.py` and `tests/test_engine.py` stay as they are. — B1-execution AC-10–AC-33
- 1.3 Rounding: each commission charge (one per fill) and each swap charge (one per day end) is rounded to cents when it is charged. A trade's `commission` and `swap` are the rounded sums of its charges. `usd` = round(price result + commission + swap, 2), with `+ 0.0` so no `-0.0`, as in `trade_result`. `points` is unchanged. — spec AC-6, AC-9, AC-19
- 1.4 An entry is checked in this order: `opposite_position`, then `invalid_stops` on the price after slippage, then `insufficient_margin` on the margin at that price. — founder, 2026-12-09 (planning); spec 6.12
- 1.5 The ask at any M1 price is the bid + `spread` × point. `spread` is `costs.spread_points` when fixed; in `"bar"` mode it is max(that M1 bar's spread, `min_spread_points`). `set_stops` and the margin check's floating result use the spread of the last processed M1 bar. The end-of-run close of a short uses the spread of the last M1 bar that opens before the end of the lowest timeframe's last bar, i.e. the bar whose close it is. — founder, 2026-12-09 (planning); spec AC-4, AC-15
- 1.6 Swaps use broker server midnights, converted only through the profile's `ServerTimeRule` (ARCH-7.6).
  - A day end is a server midnight whose ended day is Monday–Friday.
  - Before the broker processes an M1 bar at time `t`, it charges the day ends in (previous processed bar time, `t`] while a position is open. At a fill (end-of-run close included) it charges those up to the fill time.
  - So an exit filled exactly at a day end pays it; an entry filled exactly at a day end does not.
  - Because day ends are counted between processed bars, the engine's idle-bar skipping in `_feed` gives the same swaps as feeding every bar. — spec AC-9, AC-10, D-4, 6.1–6.4
- 1.7 Swap terms come from the as-of row at the day end; margin terms come from the as-of row at the fill time. Each uses that row's `contract_size`. The price result keeps the `Instrument`'s contract size (B1-walking-skeleton AC-30). A margin currency counts as the base currency when `currency_margin == currency_base != "USD"`. — spec AC-9, AC-13, 6.5
- 1.8 `costs.spread_points` stays required, with no default in the JSON Schema; it gets a description and its range (an integer ≥ 0, or `"bar"`). — founder, 2026-12-09 (planning); spec AC-30
- 1.9 The AC-3 rule (`min_spread_points` only with `"bar"`) is checked in `parse_config` after the schema check, like the duplicate-dataset rule. It is not in the schema, and not in `test_api_strategy_types.py`'s schema-vs-`bt run` table. — B1-strategy-sdk AC-31
- 1.10 Spreads live in `M1Columns` as an `array('l')` column, never as `Bar` objects. — spec 7.3; `backtester/INSIGHTS.md` 2026-12-09
- 1.11 API response models stay unchanged. `MetricsOut` and `TradeOut` drop the new keys, and `RunReader.trades` reads only `TRADES_READ_SCHEMA`. — spec AC-22; `src/backtester/entrypoints/api_runs.py:77`
- 1.12 `FILL_MODEL` stays `version: 1`; only `ENGINE_VERSION` rises to `"3"`. — B1-execution AC-32; spec AC-23, D-9
- 1.13 Broker text in error lines (currency names) reaches the terminal only through `cli.clean`. — spec 9.2
- 1.14 Files are moved with `mv`, never `git mv`; no git writes. — root `CLAUDE.md`
- 1.15 Golden results live at `tests/golden/<type>/v<version>/engine-<n>/{trades,metrics}.json`. The current `v1/` files move to `v1/engine-2/`: kept, never compared. — founder, 2026-12-09 (planning); spec D-9
- 1.16 The AC-44 test, `test_without_stops_the_results_equal_the_pre_change_code`, runs a copy of the golden case whose `instrument_specs` row has `swap_mode` 0. It compares only the baseline's columns and metric keys. — B1-execution AC-44 change note (2026-12-09)
- 1.17 `tests/fakes.py` specs rows have `swap_mode` 1, `swap_long` −7.5 and `swap_short` 2.1. Once step 2.7 wires swaps in, any `run_backtest` or `bt run` test whose position spans a server midnight changes its `usd` and USD metrics. Recompute those by hand. — `tests/fakes.py:181`

## 2. Steps

### 2.1 [ ] Spread, commission, slippage and swaps in the simulated broker
- Covers: AC-4, AC-6, AC-7, AC-8, AC-9, AC-10, AC-11
- Files: `src/backtester/domain/execution/costs.py` (new), `src/backtester/domain/execution/broker.py` (change), `src/backtester/domain/market/m1.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/app/backtest.py` (change: call site only), `tests/test_costs.py` (new), `tests/test_broker.py` (change), `tests/test_engine.py` (change), `tests/test_broker_properties.py` (change: call site only), `tests/e2e_app.py` (change: call site only)
- Skills: onion-architecture
- Do:
  - In `costs.py`:
    - `CostSettings(spread_points: int | None, min_spread_points: int = 0, commission_per_lot: float = 0.0, slippage_points: int = 0)`, frozen, where `None` means `"bar"`.
    - `Terms(swap_mode: int, swap_long: float, swap_short: float, swap_rollover3days: int, calc_mode: int, contract_size: float, margin_in_base: bool)`, frozen.
    - `day_ends(rule: ServerTimeRule, after: datetime, until: datetime) -> list[tuple[datetime, int]]`: the UTC time of each day end in (`after`, `until`] and the weekday of the day it ends (0 Sunday … 6 Saturday).
    - `commission(costs, volume) -> float` (≤ 0).
    - `swap(terms, direction, volume, point, weekday) -> float`.
  - `Broker(instrument, volume, costs: CostSettings, *, terms_at: Callable[[datetime], Terms] | None = None, rule: ServerTimeRule | None = None)`.
  - `on_bar(time, open_, high, low, close, spread: int = 0)`.
  - `finish(..., last_spread: int = 0)`.
  - `Trade` gains `commission: float = 0.0` and `swap: float = 0.0`.
  - `M1Columns.spreads`.
  - `run_engine(..., costs: CostSettings, ...)` replaces `spread_points`. It gains keyword arguments `terms_at=None` and `rule=None`, and passes the spreads through.
  - Slippage applies to market, `close`, stop-entry and stop-loss fills, capped at the bar's ask high (for a buy) or bid low (for a sell). Its value comes before the AC-27 stops check (1.4, 1.5, 1.6).
- Check: `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_broker.py tests/test_engine.py tests/test_broker_properties.py && uv run lint-imports`

### 2.2 [ ] Margin check and the strategy's account view
- Covers: AC-13, AC-14, AC-15, AC-16, AC-18
- Files: `src/backtester/domain/execution/costs.py` (change), `src/backtester/domain/execution/broker.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/domain/strategy/base.py` (change), `tests/test_costs.py` (change), `tests/test_broker.py` (change), `tests/test_engine.py` (change)
- Skills: onion-architecture
- Do:
  - In `costs.py`:
    - `AccountSettings(balance: float = 100_000.0, leverage: int = 100)`, frozen.
    - `AccountInfo(balance, equity, margin, free_margin)`, frozen, in USD.
    - `margin(terms, volume, price, leverage) -> float` by AC-13.
  - `Broker(..., account: AccountSettings = AccountSettings())`.
  - `Broker.account -> AccountInfo` by AC-15:
    - Balance: start + sum of closed trades' `usd`.
    - Floating result: the open position's price result at the last processed close (bid for a long, ask for a short), plus its swaps and commissions so far.
    - Used margin: at the average entry price.
  - `_enter` rejects with `insufficient_margin` only when `terms_at` is given (1.2, 1.4). Exits never check margin. There is no stop-out: the balance may go below 0 (spec 3.2, 6.10).
  - The strategy context gets `account` on `Context` and `_Context`, available at step times only, like `position`; in `setup` it raises `NotInSetup`. `run_engine(..., account: AccountSettings = AccountSettings())`.
- Check: `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_broker.py tests/test_engine.py && uv run lint-imports`

### 2.3 [ ] Property tests with random cost settings
- Covers: AC-26
- Files: `tests/test_broker_properties.py` (change)
- Skills: onion-architecture, python-testing-patterns
- Do:
  - Each case also draws cost settings:
    - a fixed spread, or `"bar"` with random per-bar spreads (0 included) and a floor of 0–5;
    - commission 0–10;
    - slippage 0–20;
    - balance 100–1,000,000;
    - leverage 1–1,000;
    - `Terms` with `swap_mode` 0 or 1, any rollover day, and `calc_mode` 0 (base or USD margin) or 4.
  - Pass `terms_at` and `rule`.
  - Oracles recomputed from the bars, events and trades:
    - AC-6: each trade's `commission` equals the sum of its fills' charges.
    - AC-7: each slipped fill equals the unslipped price moved by the slippage, capped at the bar's range.
    - AC-14: each filled entry's margin is ≤ the free margin, and each `insufficient_margin` rejection's margin is > it. Skip cases within 0.01 USD of the boundary.
    - AC-19: `usd` = round(price result + `commission` + `swap`, 2).
  - AC-53 uses the per-bar ask. AC-52–AC-55 keep their assertions. At least 200 cases.
- Check: `uv run pytest -q -x --tb=short tests/test_broker_properties.py`

### 2.4 [ ] Cost and account settings in the config and its schema
- Covers: AC-1, AC-2, AC-3, AC-30
- Files: `src/backtester/domain/strategy/config.py` (change), `tests/test_run_config.py` (change), `tests/test_api_strategy_types.py` (change), `tests/test_bt_run.py` (change), `tests/test_run_backtest.py` (change: stored config gains defaults)
- Skills: onion-architecture
- Do:
  - `Costs`: `spread_points: int ≥ 0 | Literal["bar"]` (keep `Whole`), `min_spread_points: int ≥ 0 = 0`, `commission_per_lot: float ≥ 0 = 0` (finite; `allow_inf_nan=False`), `slippage_points: int ≥ 0 = 0`.
  - New `Account` model: `balance: float > 0 = 100_000` (finite), `leverage: int 1–1,000 = 100`.
  - `RunConfig.account: Account = Field(default_factory=Account)`.
  - Every field has a `description`. Every field except `spread_points` shows its default in the schema (1.8).
  - AC-3 is checked in `parse_config` (1.9) with `"min_spread_points" in config.costs.model_fields_set`. The error is `ConfigError("costs.min_spread_points", 'applies only when spread_points is "bar"')`.
  - `RunConfig.cost_settings() -> CostSettings` and `.account_settings() -> AccountSettings`.
  - `record.json`'s `config` now holds the defaults: update the tests that pin it (`backtester/INSIGHTS.md` 2026-12-09).
- Check: `uv run pytest -q -x --tb=short tests/test_run_config.py tests/test_api_strategy_types.py tests/test_bt_run.py tests/test_run_backtest.py tests/test_strategy_configs.py`

### 2.5 [ ] Run checks: unsupported swap and margin modes, the zero-spread warning, cost settings into the run
- Covers: AC-5, AC-12, AC-17
- Files: `src/backtester/domain/execution/costs.py` (change), `src/backtester/app/specs.py` (change), `src/backtester/app/backtest.py` (change), `tests/test_costs.py` (change), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change)
- Skills: onion-architecture
- Do:
  - `costs.unsupported(symbol: str, rows: list[Row], start: datetime, end: datetime) -> str | None`: the AC-12 or AC-17 text for the first row (by `valid_from`) whose validity overlaps [`start`, `end`). A row covers [its `valid_from`, the next row's `valid_from`); the earliest row also covers all time before it. Within a row, check swap mode, then calc mode, then fixed margin, then margin currency.
  - `app/specs.py`: `terms(row) -> Terms` (1.7).
  - In `run_backtest`, after `_specs` and before the first M1 month is read: take the symbol's rows from `datasets.rows(specs.info)` and raise `RunError` with the `unsupported` text.
  - After the M1 loop, in `"bar"` mode with floor 0, print the AC-5 warning through `progress` when any `m1.spreads` value is 0.
  - Pass `config.cost_settings()` to `run_engine`. `terms_at` stays unwired until 2.7, so golden results don't change yet.
- Check: `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_run_backtest.py tests/test_bt_run.py`

### 2.6 [ ] Golden results per type version and engine version
- Covers: AC-24, AC-25
- Files: `tests/golden.py` (change), `tests/test_golden.py` (change), `tests/golden/sample_ma_cross/v1/trades.json` and `metrics.json` (move to `v1/engine-2/`)
- Skills: onion-architecture
- Do:
  - `problems(types, root, engine=ENGINE_VERSION)` and `write(type_id, root, types, engine=ENGINE_VERSION)` read and write `<root>/<type>/v<version>/engine-<engine>/`.
  - The texts follow AC-25: `no golden result for <type> v<version> on engine <engine>; write it with uv run python tests/golden.py write <type>`, and `<type> v<version> already has a golden result on engine <engine>; raise a version`.
  - Move the v1 files with `mv` (1.14, 1.15). `ENGINE_VERSION` is still `"2"` here.
- Check: `uv run pytest -q -x --tb=short tests/test_golden.py`

### 2.7 [ ] Swaps and margin in runs, net trades and metrics, the costs line, engine version 3
- Covers: AC-19, AC-20, AC-21, AC-22, AC-23
- Files: `src/backtester/app/backtest.py` (change), `src/backtester/app/engine.py` (change), `src/backtester/domain/metrics/metrics.py` (change), `src/backtester/adapters/storage/run_files.py` (change), `src/backtester/entrypoints/cli.py` (change), `tests/test_metrics.py` (change), `tests/test_run_files.py` (change), `tests/test_api_runs.py` (change), `tests/test_run_backtest.py` (change), `tests/test_bt_run.py` (change), `tests/test_golden.py` (change), `tests/golden/sample_ma_cross/v1/engine-3/` (new, written by the command)
- Skills: onion-architecture
- Do:
  - `run_backtest` passes these to `run_engine`:
    - `terms_at=lambda t: terms(specs.data.row((symbol,), t))`;
    - `rule=profile.server_time`;
    - `account=config.account_settings()`.
  - `ENGINE_VERSION = "3"`.
  - `metrics(trades, starting_balance)` gets the balance from the config. `Metrics` gains `commission_usd` and `swap_usd` at the end.
  - `TRADES_SCHEMA` gains `commission` and `swap` (float64) after `ambiguous`. `TRADES_READ_SCHEMA` and the API models stay as they are (1.11).
  - `_summary` prints `costs: commission <x.xx> USD, swap <y.yy> USD` after the orders line.
  - Add an API test (AC-22): a run with the new columns and keys answers with exactly the old fields.
  - Recompute the swap-affected expectations by hand (1.17). EURUSD golden row: a long pays −0.7 × 0.00001 × 100,000 × 1 = −0.70 USD per day end, and −2.10 at the end of a Wednesday.
  - Change the AC-44 test as 1.16 says.
  - Run `uv run python tests/golden.py write sample_ma_cross` and check one engine-3 trade's `swap` by hand.
- Check: `uv run pytest -q -x --tb=short tests/test_metrics.py tests/test_run_files.py tests/test_api_runs.py tests/test_run_backtest.py tests/test_bt_run.py tests/test_golden.py`

### 2.8 [ ] Bar-spread sample config and the 2021–2025 runs
- Covers: AC-27, AC-28, AC-29
- Files: `strategies/sample_ma_cross/eurusd_m1_bar_spread.json` (new)
- Skills: —
- Do:
  - The file is `eurusd_m1.json` with `costs` `{"spread_points": "bar", "min_spread_points": 2, "commission_per_lot": 3.5}`.
  - With `local` deployed (`./deploy.sh local`), run the two commands of AC-28 and AC-29 with `local` in place of `server`. Report each run's `costs:` line, wall time and peak memory.
  - The `server` runs are for the founder after merge and deploy (founder, 2026-12-09, planning).
- Check: `uv run pytest -q -x --tb=short tests/test_strategy_configs.py && grep -F '"spread_points": "bar"' strategies/sample_ma_cross/eurusd_m1_bar_spread.json`

## 3. Verification

- AC-1 — `uv run pytest -q -x --tb=short tests/test_run_config.py`
- AC-2 — `uv run pytest -q -x --tb=short tests/test_run_config.py`
- AC-30 — `uv run pytest -q -x --tb=short tests/test_api_strategy_types.py`
- AC-3 — `uv run pytest -q -x --tb=short tests/test_run_config.py tests/test_bt_run.py`
- AC-4 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-5 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py`
- AC-6 — `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_broker.py`
- AC-7 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-8 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-9 — `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_broker.py`
- AC-10 — `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_broker.py`
- AC-11 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-12 — `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_run_backtest.py`
- AC-13 — `uv run pytest -q -x --tb=short tests/test_costs.py`
- AC-14 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-15 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-16 — `uv run pytest -q -x --tb=short tests/test_broker.py`
- AC-17 — `uv run pytest -q -x --tb=short tests/test_costs.py tests/test_run_backtest.py`
- AC-18 — `uv run pytest -q -x --tb=short tests/test_engine.py`
- AC-19 — `uv run pytest -q -x --tb=short tests/test_broker.py tests/test_run_files.py`
- AC-20 — `uv run pytest -q -x --tb=short tests/test_metrics.py tests/test_run_backtest.py`
- AC-21 — `uv run pytest -q -x --tb=short tests/test_bt_run.py`
- AC-22 — `uv run pytest -q -x --tb=short tests/test_api_runs.py`
- AC-23 — `uv run pytest -q -x --tb=short tests/test_run_backtest.py`
- AC-24 — `uv run pytest -q -x --tb=short tests/test_golden.py`
- AC-25 — `uv run pytest -q -x --tb=short tests/test_golden.py`
- AC-26 — `uv run pytest -q -x --tb=short tests/test_broker_properties.py`
- AC-27 — `uv run pytest -q -x --tb=short tests/test_strategy_configs.py`
- AC-28 — On `local` (step 2.8) and, after merge and `./deploy.sh server`, on `server` by the founder: `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2021-01-01 --to 2025-12-31` exits 0 and prints a `costs:` line whose swap is not 0.
- AC-29 — On `local` (step 2.8) and on `server` by the founder: `./bt.sh server run strategies/sample_ma_cross/eurusd_m1_bar_spread.json --from 2021-01-01 --to 2025-12-31` exits 0 and prints a `costs:` line whose commission is below 0.

## 4. Open findings

_None._
