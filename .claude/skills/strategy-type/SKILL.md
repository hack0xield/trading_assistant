---
name: strategy-type
description: How to add or change a strategy type in backtester/. Use when adding a new strategy type, changing a type's rules or parameters, or building on the shared indicators, filters, sizing and exits (B1-shared-parts).
---

# Strategy type

1. Start a new type with `uv run bt new-type <name>` in a source checkout (`^[a-z][a-z0-9_]*$`, at most 40 characters). It writes `src/backtester/domain/strategy/<name>.py` (version 1, every part off, `sizes_by_risk = True`), registers it in `registry.py`, writes `strategies/<name>/example.json` and the golden case `tests/golden/<name>/case/`. Then run the command it prints: `uv run python tests/golden.py write <name>`. A type that uses no shared filters or exits is written by hand as a package (`domain/strategy/<type>/rules.py`, `strategy.py`, as `atr_zone_e50`), since the scaffold carries `EntryFilters`, `Exits`, a EURUSD golden case and `example.json` (founder). A change to a `Strategy` classmethod signature (such as `config_problem` gaining `account_mode`) also changes `templates/strategy_type.py.tmpl`; only the `slow` `tests/test_new_type.py` catches a stale one.
2. `src/backtester/domain/strategy/sample_ma_cross.py` is the reference type built from every part. Change the entry rules in `on_step`; keep the parts. `ctx.close()` and a market order fill at the next M1 bar's open, which carries the step's own time, so the position stays open for the rest of `on_step`; the type sees the exit in `ctx.trades` only at the next step.
3. Build from the shared parts and never copy an indicator into a type. Shared parts:
   - `domain/indicators/sma.py` `Sma(n)`; `atr.py` `Atr(n)` (as MT5); `zigzag.py` `ZigZag(depth, deviation, backstep)`; `wilder_atr.py` `WilderAtr(n)` (Wilder smoothing from the first bar); `atr_zigzag.py` `AtrZigZag(atr_period, zz_mult)` (candidates from closes beyond a multiple of the Wilder ATR).
   - `domain/strategy/parts/params.py`: `SessionParams` (`session`), `VolatilityParams` (`atr_bars`, `min_atr_points`, `max_atr_points`), `ExitParams` (`trail_points`, `trail_start_points`, `breakeven_at_points`, `breakeven_offset_points`, `partial_at_points`, `partial_percent`, `max_bars`). Mix them into the type's `Params`.
   - `parts/filters.py` `EntryFilters(params)`: `on_step(ctx)` every step, `allows(ctx, price)` before an entry (session and volatility).
   - `parts/sizing.py` `size`, `Sizing`, `VolumeRules`; in a type, `ctx.size(entry, stop)` and `ctx.volume_rules`. Set `sizes_by_risk = True` and make `config_problem` refuse `percent` and `money` risk without a stop. A refusal records the `entry blocked` signal with its reason.
   - `parts/exits.py` `Exits(params)`: `on_step(ctx) -> bool` runs the trailing stop, break-even, partial close and time stop; True when it closed the whole position.
4. Every parameter has a `description`, an `x-category` and a range (`ge`, `le` or `Literal`). The default of an optional part is off. A type whose `config_problem` needs datasets also sets `default_datasets`, or Launch from its defaults sends none and `POST /api/v1/jobs` answers 422.
5. When a change moves any result, raise the type's `version` and write the golden result again (`uv run python tests/golden.py write <name>`). An old version's result stays. A golden case needs `NOW` in `tests/golden.py` after its last bar month (a month current at `NOW` is read from the terminal) and `trading_calendar` rows for its symbol in its `broker.json`, times as ISO `…000000Z` (`tests/golden/atr_zone_e50/case/broker.json`).
6. Commit configs under `strategies/<type>/<name>.json`. Tests of a type that sizes pass `rules_at` to `run_engine` (`backtester/INSIGHTS.md`).
7. Check with `./check.sh` in `backtester/`; layers per the `onion-architecture` skill (a type is `domain`).
