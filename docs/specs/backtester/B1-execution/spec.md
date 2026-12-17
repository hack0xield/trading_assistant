# B1: Execution: order types, M1 fill model, order and signal records, golden and property tests

- Status: done
- Stage: `B1.20`, `B1.24`, `B1.33`, `B1.36` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-strategy-sdk` D-4 (D-1)
- Changed later: B1-costs-margin (2026-12-09, after this spec was done): AC-10, AC-12, AC-13, AC-19, AC-44, AC-46, AC-48, D-10
- Changed later: B1-shared-parts (2026-12-11, after this spec was done): AC-3
- Changed later: B2-run-viewer (2026-12-11, after this spec was done): AC-41
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): 3.7, AC-1, AC-2, AC-24, AC-34, AC-39, D-3

## 1. Problem and motivation

- 1.1 The simulated broker knows only market buy, sell and close, fills at the next open of the strategy's lowest timeframe, and holds one position of the run's volume (`B1-walking-skeleton` AC-24–AC-27, `B1-strategy-sdk` AC-19). Nothing records orders, and nothing tells the strategy whether a position closed by its stop or its target.
- 1.2 The founder's first strategy, `margin_zone_e50`, needs a stop loss and a take profit on every trade, active at all times and checked on bid or ask; a limit entry at E50 for the chain; the stop counted first when one bar reaches both, with a flag; and no fill before the first price after the decision (strategy source rev 2 §5–§9, §14.3).
- 1.3 Other strategies may add to a position or close part of it (founder, 2026-12-09), so the broker offers scale-in and partial close too; a strategy that forbids them, as `margin_zone_e50` does, simply never calls them.
- 1.4 To debug a run against the strategy's rules, the founder needs to see when each rule fired (a level crossed, a warning reset, a pending order decided), not only the trades (BTS-1.35, founder, 2026-12-09).
- 1.5 Type versions (`B1-strategy-sdk` D-8) mean nothing until a test fails when a type's result changes under the same version, and the simulator's invariants have no test (B1.33).
- 1.6 The user is the admin (the founder), who writes strategy types with Claude and reads runs to check them. Every later B1 block (costs, the first strategy) builds on this broker.

## 2. Goals

- 2.1 Every order type of B1.20 in the strategy context: market, limit and stop entries with an attached stop loss and take profit, expiry, one-cancels-other groups, scale-in, partial close, cancel and change (D-3, D-9).
- 2.2 One fill model on M1 bars for every run, with bid and ask, gaps, and a fixed same-bar order that takes the worse outcome and flags it (D-1, D-2, D-6).
- 2.3 Order events, signals and richer trades stored with each run (D-4, D-5, D-8).
- 2.4 A golden-result test per registered strategy type, pinned to its version, and property tests of the simulator's invariants, run by `./check.sh` (D-10).
- 2.5 Progress output for `bt run` and one measured 5-year M1 run on the server, to set the job timeout later (D-7).

## 3. Non-goals

- 3.1 `B1.21`, `B1.22`, `B1.23` — the bar spread, commission, slippage, swaps, margin and currency conversion belong to `B1-costs-margin`. Here the ask is the bid plus the config's fixed `spread_points`, fills have no slippage, and no order is refused for margin.
- 3.2 `B5.3` — looking inside an M1 bar with ticks. The same-bar rule of D-2 is the only one until then.
- 3.3 `B1.14` — shared exits built on these orders (trailing stop, break-even, time stop, partial-close exits) and sizing modes belong to `B1-shared-parts`. Here an order's volume is the run's `risk.volume` or a number the strategy gives.
- 3.4 `B2.2`, `B2.8` — pending orders and signals on the chart, and the orders and signals tables, belong to `B2-run-viewer` and `B2-run-panels`. No endpoint or screen changes here; `GET /api/v1/runs/{run_id}/trades` keeps its shape.
- 3.5 `B1.26`, `B1.27` — metrics beyond `B1-walking-skeleton` AC-37 (average R, profit factor) and the complete run record belong to `B1-run-store`. This spec stores what they need: each trade's initial stop and the run's fill model.
- 3.6 `B3.1`, `B3.8` — trade signals of a signal run and the MT5 demo broker belong to `B3-live-runner` and `B3-live-events`. How scale-in and partial close map onto the hedging demo account (each MT5 order is its own position there) is theirs to settle.
- 3.7 Hedging: two positions, or a long and a short, open at once in one run. No known strategy needs it (D-3). *Changed after this spec was done, by B1-independent-positions AC-1, AC-11 (D-1), 2026-12-17: `account.mode` `hedging` lets a run hold several positions, long and short together; `netting`, the default, keeps this non-goal's one position.*
- 3.8 Orders that cancel themselves when a price is touched before they fill (strategy source §14.3, "MZ0 before the fill cancels the limit") belong to `B1-mz-e50-chain`, the first spec that needs them.
- 3.9 A run time target or timeout. The measured time (AC-56) sets the job timeout of B4.9 in `B4-jobs` (D-7).
- 3.10 Later: a "best case" or both-scenarios output for ambiguous bars (strategy source §8 allows it for sensitivity), signals declared in advance like chart elements, an event log beyond orders and signals.

## 4. User stories

- 4.1 As the admin, I write a strategy that places a market sell with a stop and a target after the second daily close; the run fills it at the first M1 price after the close, and the trade shows `stop_loss` or `take_profit` as its exit reason, with `ambiguous` set when one M1 bar reached both.
- 4.2 As the admin, I debug a run by reading `signals.parquet` next to `orders.parquet`: the strategy's `e50_cross` signals, the limit it placed after one of them, and when that limit filled or was cancelled.

## 5. Acceptance criteria

### Orders the strategy can place

- **AC-1** The strategy context shall offer, besides the members of `B1-strategy-sdk` AC-11: `buy` and `sell` (market), `buy_limit`, `sell_limit`, `buy_stop` and `sell_stop` (pending, at a price), each taking an optional `volume`, `sl` and `tp`, and the pending ones also an optional `expires` (a UTC time) and `oco` (a group name); `close` with an optional `volume`; `cancel(order_id)`; `change(order_id, …)` of a pending order's price, `sl`, `tp` or `expires`; `set_stops(sl, tp)` of the open position; `orders` (the pending orders); `trades` (the closed trades, oldest first); `signal(name, price, text)`; each order call returns the order's ID (D-3, D-9). (covers `B1.20`, `BTS-1.2`) *Changed after this spec was done, by B1-independent-positions AC-6, AC-9 (D-3), 2026-12-17: entry order calls also take `tag`, and `close` and `set_stops` take `position`, required in `hedging` mode.*
- **AC-2** The strategy context's `position` shall be none or the open position with its direction, volume, average entry price, time of its first fill, stop loss and take profit (D-3). (covers `B1.20`) *Changed after this spec was done, by B1-independent-positions AC-4, AC-8 (D-3, D-4), 2026-12-17: the context also offers `positions`; in `hedging` mode reading `position` fails the run.*
- **AC-3** WHEN an order call gives no `volume`, the simulated broker shall use the config's `risk.volume`. (covers `B1.20`) *Changed after this spec was done, by B1-shared-parts AC-43 (D-2), 2026-12-11: under `risk` mode `percent` or `money` there is no default volume, and such an order call raises ValueError.*
- **AC-4** IF an order call gives a price, `sl`, `tp` or `volume` that is not a finite number above 0, an `expires` not after the step time, `oco` on a market order or a `close`, or `cancel` or `change` an ID that is not a pending order of the run, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.20`)
- **AC-5** IF the strategy places, cancels or changes an order, or records a signal, during `setup`, THEN `bt run` shall exit 1 with the text of `B1-strategy-sdk` AC-12. (covers `B1.20`, `B1.36`)
- **AC-6** The simulated broker shall give order IDs as integers from 1, in the order the strategy places its orders. (covers `B1.36`)

### When and on which bars orders fill

- **AC-7** The simulated broker shall check orders against the run's M1 bars, whatever the run's timeframes, and make no bridge request a run of the same symbol and period on M1 alone would not make (D-1). (covers `B1.24`, `ARCH-3.6`)
- **AC-8** WHEN the strategy places an order at step time `T`, the simulated broker shall first consider it on the first M1 bar whose open time is at or after `T` (D-1). (covers `B1.20`, `ARCH-7.5`)
- **AC-9** WHEN `on_step` runs at step time `T`, the simulated broker shall have processed every M1 bar whose close time is at or before `T`, and no later one. (covers `B1.20`, `ARCH-7.5`)
- **AC-10** The simulated broker shall fill a market buy at the ask open and a market sell at the bid open of the M1 bar of AC-8, where the ask is the bid plus `costs.spread_points` points (D-1). (covers `B1.20`) *Changed after this spec was done, by B1-costs-margin AC-4, AC-7 (D-1, D-3), 2026-12-09: with `costs.spread_points` `"bar"` the ask is the bid plus each M1 bar's spread, floored at `costs.min_spread_points`; market fills move by `costs.slippage_points`.*
- **AC-11** The simulated broker shall fill a buy limit at `L` on the first M1 bar whose ask low is at or below `L`, at the lower of `L` and the ask open, and a sell limit at `L` on the first M1 bar whose bid high is at or above `L`, at the higher of `L` and the bid open (D-6). (covers `B1.20`)
- **AC-12** The simulated broker shall fill a buy stop at `S` on the first M1 bar whose ask high is at or above `S`, at the higher of `S` and the ask open, and a sell stop at `S` on the first M1 bar whose bid low is at or below `S`, at the lower of `S` and the bid open (D-6). (covers `B1.20`) *Changed after this spec was done, by B1-costs-margin AC-7 (D-3), 2026-12-09: stop fills move by `costs.slippage_points` against the account, capped at the bar's range.*
- **AC-13** WHILE a long position is open, the simulated broker shall close it at its stop loss `SL` on the first M1 bar whose bid low is at or below `SL`, at the lower of `SL` and the bid open, and at its take profit `TP` on the first M1 bar whose bid high is at or above `TP`, at the higher of `TP` and the bid open; a short position mirrored on the ask (D-6). (covers `B1.20`) *Changed after this spec was done, by B1-costs-margin AC-7 (D-3), 2026-12-09: stop-loss fills move by `costs.slippage_points` against the account, capped at the bar's range; take profits do not.*
- **AC-14** The simulated broker shall round every fill price to the instrument's digits. (covers `B1.20`)
- **AC-15** WHILE a pending order has `expires`, the simulated broker shall not fill it on an M1 bar whose open time is at or after `expires`, and shall record it as expired at `expires`. (covers `B1.20`)
- **AC-16** WHEN an order of an `oco` group fills, the simulated broker shall cancel the other pending orders of that group with reason `oco` at the fill's time. (covers `B1.20`)
- **AC-17** WHEN the strategy cancels a pending order or changes it at step time `T`, the simulated broker shall apply it before it processes the M1 bar of AC-8. (covers `B1.20`)

### Position: scale-in, partial close, stops

- **AC-18** WHEN an entry order fills in the direction of the open position, the simulated broker shall add its volume to the position and set the position's average entry price to the volume-weighted average of its entry fills (D-3). (covers `B1.20`)
- **AC-19** WHEN a `close` with a `volume` below the position's volume fills, the simulated broker shall close that volume at the bid open for a long or the ask open for a short, and keep the rest open at the same average entry price (D-3). (covers `B1.20`) *Changed after this spec was done, by B1-costs-margin AC-7 (D-3), 2026-12-09: partial-close fills move by `costs.slippage_points` against the account.*
- **AC-20** WHEN a `close` without a `volume`, or with the position's whole volume, fills, the simulated broker shall close the whole position with exit reason `signal`. (covers `B1.20`)
- **AC-21** WHEN an entry order with `sl` or `tp` fills, the simulated broker shall set the position's stop loss or take profit to that value; an order without them shall leave the position's values as they are (D-9). (covers `B1.20`)
- **AC-22** WHEN the strategy calls `set_stops` while a position is open, the simulated broker shall replace the position's stop loss and take profit, `None` removing one. (covers `B1.20`)
- **AC-23** WHEN a stop loss or a take profit fills, the simulated broker shall close the whole position with exit reason `stop_loss` or `take_profit`. (covers `B1.20`)

### Refused orders

- **AC-24** IF an entry order would fill while a position in the other direction is open, THEN the simulated broker shall not fill it and shall record it as rejected with reason `opposite_position` (D-3). (covers `B1.20`) *Changed after this spec was done, by B1-independent-positions AC-12 (D-1), 2026-12-17: in `hedging` mode an opposite entry opens its own position and is never rejected `opposite_position`.*
- **AC-25** IF a `close` would fill while no position is open, or with a volume above the position's, THEN the simulated broker shall not fill it and shall record it as rejected with reason `no_position` or `volume_exceeds_position`. (covers `B1.20`)
- **AC-26** IF a pending order is placed or changed with a buy's `sl` at or above its price or `tp` at or below it (a sell's mirrored), THEN the simulated broker shall record it as rejected with reason `invalid_stops` at the step time and never fill it. (covers `B1.20`)
- **AC-27** IF an entry fills at a price at or beyond the stop loss or the take profit the position would get (a long's `sl` at or above the fill or `tp` at or below it, a short's mirrored), THEN the simulated broker shall undo the fill, leave the position as it was and record the order as rejected with reason `invalid_stops` (strategy source §14.3). (covers `B1.20`)
- **AC-28** IF `set_stops` gives a long a stop loss at or above the bid of the last processed M1 close, or a take profit at or below it (a short's mirrored on the ask), THEN the simulated broker shall leave the position's stops as they were and record the change as rejected with reason `invalid_stops`. (covers `B1.20`)

### Same-bar rule

- **AC-29** The simulated broker shall process each M1 bar in this order (D-2): (1) at the open: a stop loss or take profit the open has reached, then market orders and `close` in the order placed, then pending orders the open has reached, in the order placed; (2) inside the bar: the position's stop loss; then pending orders the bar reaches, the one whose price is nearest the bar's open first; then, for a position into which no entry filled inside this bar, its take profit. (covers `B1.24`)
- **AC-30** WHEN an entry, a scale-in included, fills inside an M1 bar (not at its open), the simulated broker shall close the position at its stop loss in that bar if the bar reaches it, and shall not fill its take profit in that bar (D-2). (covers `B1.24`)
- **AC-31** WHEN the same-bar rule decides a trade's outcome within one M1 bar where the bar's prices do not tell the order (its stop loss and take profit both reached; an entry inside a bar that also reaches the position's stop loss or take profit; two orders of one `oco` group both reached), the simulated broker shall set that trade's `ambiguous` to true (D-2). (covers `B1.24`)
- **AC-32** WHEN a run finishes, its `record.json` shall hold `fill_model`: `{"timeframe": "M1", "same_bar": "worst_case", "version": 1}` (D-2). (covers `B1.24`, `BTS-1.10`)

### End of run

- **AC-33** WHEN the run's last step is done, the simulated broker shall record each pending order whose `expires` is at or before the end of the run's period (the end of its `--to` broker day) as expired at `expires`, then cancel every other pending order with reason `end_of_run` at the last step time, and close an open position as `B1-strategy-sdk` AC-21 says (D-11). (covers `B1.20`, `B1.33`)

### Records

- **AC-34** WHEN a run finishes, `bt run` shall write `orders.parquet` with one row per order event: the order ID (null for type `position`), the event time (UTC), the event (`placed`, `changed`, `filled`, `cancelled`, `expired` or `rejected`), the type (`market`, `limit`, `stop`, `close` or `position`), the side (`buy` or `sell`), the volume, the price (null for `market` and `close`), `sl`, `tp`, `expires`, `oco`, the fill price (null unless `filled`) and the reason (null unless `cancelled`, `expired`, `rejected`, or `filled` of type `position`), sorted by event time, then by the order the events happened. (covers `B1.36`, `BTS-1.35`) *Changed after this spec was done, by B1-independent-positions AC-24, 2026-12-17: `orders.parquet` adds `position_id` and `tag`.*
- **AC-35** WHEN the strategy calls `set_stops`, `bt run` shall record a `changed` event of type `position` with the new `sl` and `tp`. (covers `B1.36`)
- **AC-61** WHEN a position's stop loss, take profit or end-of-run close fills, `bt run` shall record a `filled` event of type `position` with no order ID, the closing side, the closed volume, the fill price and the reason `stop_loss`, `take_profit` or `end_of_run`. (covers `B1.36`, `BTS-1.35`)
- **AC-36** The strategy context's `signal(name, price=None, text=None)` shall store a signal at the current step time with its name, price and text (D-5). (covers `B1.36`, `BTS-1.35`)
- **AC-37** IF a signal has an empty name, a name over 40 characters or with a control character, a price that is not a finite number, or a text over 200 characters **[P]** or with a control character, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.36`)
- **AC-38** WHEN a run finishes, `bt run` shall write `signals.parquet` with one row per signal: the step time (UTC), the name, the price and the text, sorted by step time, then by the order recorded. (covers `B1.36`, `BTS-1.35`)
- **AC-39** WHEN a run finishes, `trades.parquet` shall hold, besides the columns of `B1-walking-skeleton` AC-36, `initial_sl` and `initial_tp` (the position's stops right after its first fill, null when none) and `ambiguous`, with exit reasons `signal`, `stop_loss`, `take_profit` or `end_of_run` (D-4). (covers `B1.36`, `BTS-1.8`) *Changed after this spec was done, by B1-independent-positions AC-25, 2026-12-17: `trades.parquet` adds `position_id` and `tag`.*
- **AC-40** WHEN a trade had several entry or exit fills, its row shall hold the first entry time, the volume-weighted average entry price, the last exit time, the volume-weighted average exit price, the total entered volume, the exit reason of the last exit, the result in USD summed over its exits, and the result in points `Σ (exit − average entry) × direction / point × exit volume / total volume` (D-4). (covers `B1.20`, `BTS-1.8`)
- **AC-41** WHEN `GET /api/v1/runs/{run_id}/trades` or the chart endpoint names a run stored before this spec, the API shall answer as it did before. (covers `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-5, 2026-12-11: the trades answer adds `initial_sl` and `initial_tp`, null for runs stored before this spec.*

### `sample_ma_cross`

- **AC-42** The `sample_ma_cross` parameter schema shall add `stop_points` and `target_points`, integers from 0 to 100,000 with default 0 (none), category `Exit` **[P]**; WHEN either is above 0, each entry shall carry a stop loss or take profit that many points from the last closed bar's close (D-8). (covers `B1.20`)
- **AC-43** WHEN `sample_ma_cross` sees a cross, it shall record a signal `cross up` or `cross down` with the close of that bar. (covers `B1.36`)
- **AC-44** WHEN `strategies/sample_ma_cross/eurusd_h1.json` runs on the same cached bars, period and seed as the code before this spec, the columns of `trades.parquet` that code wrote and `metrics.json` shall be equal to that code's, except that the `entry_time` or `exit_time` of a fill shall be the open time of the M1 bar it filled on (AC-8) (D-8). (covers `B1.20`, `BTS-1.10`) *Changed after this spec was done, by B1-costs-margin AC-9, AC-19, AC-20 (D-4, D-8), 2026-12-09: swaps now change `usd` and the USD metrics of `eurusd_h1.json`, and `metrics.json` adds `commission_usd` and `swap_usd`; the equality holds for the columns and metrics that code wrote when the symbol's `instrument_specs` row has `swap_mode` 0.*

### Golden results

- **AC-45** IF a registered strategy type has no committed golden case (an M1 bar file of at most 2 MB **[P]**, a config and the broker data the run needs), THEN `./check.sh` shall fail and name the type (D-10). (covers `B1.33`)
- **AC-46** IF a registered type has no expected result for its current version, THEN `./check.sh` shall fail with `no golden result for <type> v<version>; write it with <command>` (D-10). (covers `B1.33`, `B1.18`) *Changed after this spec was done, by B1-costs-margin AC-24, AC-25 (D-9), 2026-12-09: expected results are kept per type version and engine version, and the text names the engine.*
- **AC-47** IF a golden run's `trades.parquet` or `metrics.json` differs from the expected result for its type's version, THEN `./check.sh` shall fail, naming the type, the version and the first differing trade or metric (D-10). (covers `B1.33`, `B1.18`)
- **AC-48** IF the command of AC-46 is run for a type whose current version already has an expected result, THEN it shall exit 1 with `<type> v<version> already has a golden result; raise the version` and write nothing (D-10). (covers `B1.33`, `B1.18`) *Changed after this spec was done, by B1-costs-margin AC-25 (D-9), 2026-12-09: the command refuses an existing type version and engine version pair.*
- **AC-49** WHILE the bridge or the terminal is down, the golden runs shall pass as they do when it is up. (covers `B1.33`, `ARCH-3.6`)
- **AC-50** The golden case of `sample_ma_cross` shall run one month of real EURUSD M1 bars on H1 with `stop_points` and `target_points` above 0 and give at least one `stop_loss` and one `take_profit` exit. (covers `B1.33`)

### Property tests

- **AC-51** The `./check.sh` script shall run property tests that generate at least 200 **[P]** cases of random M1 bars (gaps included) and random sequences of every order call of AC-1, and fail when any of AC-52–AC-55 does not hold. (covers `B1.33`)
- **AC-52** The simulated broker shall never fill an order on an M1 bar that opens before the order's step time. (covers `B1.33`, `ARCH-7.5`)
- **AC-53** The simulated broker shall fill each order at most once, at a price inside its M1 bar's bid range for a sell or ask range for a buy, and end each order in exactly one of `filled`, `cancelled`, `expired` or `rejected`. (covers `B1.33`)
- **AC-54** The final balance in `metrics.json` shall equal the starting balance plus the sum of the trades' results in USD. (covers `B1.33`, `BTS-1.8`)
- **AC-55** WHEN the same config and seed run with the same `--from`, once with `--to` broker day `d` and once with a later `--to`, the rows of `orders.parquet` and `signals.parquet` with a time up to the end of `d`, other than `end_of_run` rows, and the trades closed by then, other than `end_of_run` exits, shall be equal in both runs. (covers `B1.33`, `ARCH-7.5`)

### Progress and run time

- **AC-56** WHILE `bt run` runs the engine, it shall print `processed <YYYY-MM>` to stderr when it finishes the M1 bars of each calendar month in broker server time (D-7). (covers `B1.20`)
- **AC-57** WHEN a run finishes, `bt run` shall print, after the metrics of `B1-walking-skeleton` AC-39, the line `orders: <n> placed, <n> filled, <n> cancelled, <n> expired, <n> rejected; signals: <n>; ambiguous trades: <n>`. (covers `B1.36`)

### Deploy

- **AC-58** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_m1.json --from 2021-01-01 --to 2025-12-31` shall exit 0 and write `orders.parquet` and `signals.parquet`, and its trades shall include `stop_loss` and `take_profit` exits. (covers `B1.20`, `B1.36`, `ARCH-2.5`)
- **AC-59** WHEN the AC-58 run has finished on the server, `backtester/INSIGHTS.md` shall hold its wall time and peak memory, measured with the M1 cache already filled (D-7). (covers `B1.20`)
- **AC-60** The committed config `strategies/sample_ma_cross/eurusd_m1.json` shall run `sample_ma_cross` on `EURUSD` `M1` with volume 1.0, 10 spread points, `fast` 10, `slow` 30, `stop_points` 100 and `target_points` 200 **[P]**. (covers `B1.20`)

## 6. Edge cases

- 6.1 An order placed on Friday's last step → considered first on Monday's first M1 bar (AC-8); a stop loss passed by the weekend gap fills at Monday's open, worse than its price (AC-13).
- 6.2 A buy limit whose price is already above the ask open of its first bar → fills at that open, which is better than the limit (AC-11).
- 6.3 A position's stop loss and a pending scale-in limit both reached inside one M1 bar → the stop loss first (AC-29), then the limit opens a new position, which can hit its own stop loss in the same bar (AC-30); both trades are flagged (AC-31).
- 6.4 `close` then `buy` in one step with a short open (`sample_ma_cross`) → both fill at the same M1 open in that order (AC-29); the buy is not refused, since the short is closed first.
- 6.5 Two `close` orders with volumes in one step, together above the position → the first fills, the second is rejected `volume_exceeds_position` (AC-25).
- 6.6 A stop loss and a strategy `close` at the same M1 open → the stop loss fills (AC-29) and the `close` is rejected `no_position` (AC-25), as strategy source §8 orders them.
- 6.7 A pending order's `expires` falls inside a weekend or another gap in the M1 bars → recorded expired at `expires` when the next M1 bar is processed (AC-15); when the gap runs past the run's last M1 bar and `expires` is at or before the end of the `--to` broker day, recorded expired at `expires` at the end of the run, not cancelled `end_of_run`, so a run with a later `--to` records the same row (AC-33, AC-55).
- 6.8 An order cancelled at the step it was placed → `placed` then `cancelled` at the same time, never considered on a bar (AC-17).
- 6.9 A run whose strategy timeframe is M1 → the M1 bar of AC-8 is the one after the step's bar; fills match `B1-walking-skeleton` AC-24.
- 6.10 A trade still open at the end → `end_of_run` exit as today; a scheduled `close` not yet filled is cancelled `end_of_run` (AC-33).
- 6.11 M1 bars missing inside the run (a data gap) → orders wait for the next M1 bar; the gap shows in the quality summary (`B1-market-data` AC-26).
- 6.12 `set_stops` with no position open → `bt run` exits 1 with the text of `B1-walking-skeleton` AC-8.
- 6.13 A strategy that never places an order → empty `orders.parquet` and `trades.parquet` with their columns.
- 6.14 Runs stored before this spec → no `orders.parquet`, `signals.parquet` or `fill_model`; they open as before (AC-41).

## 7. Non-functional requirements

- 7.1 Load on the terminal: none added. M1 bars are the months the cache already holds for every run (`B1-market-data` D-1); golden and property tests use no bridge (AC-49).
- 7.2 Determinism: one fixed order per M1 bar (AC-29), order IDs in placement order (AC-6), records sorted (AC-34, AC-38); reruns give equal files (`B1-walking-skeleton` AC-31).
- 7.3 Observability: progress per month to stderr (AC-56); every refused order is a `rejected` row with its reason (AC-24–AC-28).
- 7.4 Performance: no target (D-7). The loop over M1 bars does work only while an order or a stopped position needs it; the measured time is recorded (AC-59).

## 8. Inputs (provenance)

- 8.1 M1 bars of the run's symbol and period — [reused: `B1-market-data` AC-1, AC-2]
- 8.2 Strategy configs and the type registry — [reused: `B1-strategy-sdk` AC-1, AC-27]
- 8.3 Instrument digits and point — [reused: `B1-reference-data` AC-35]
- 8.4 Golden bar files, configs and expected results — [deterministic: files committed in the repo]
- 8.5 The run's trades, orders and signals — [deterministic: computed by the engine from the inputs above]
- 8.6 MT5 bars — [external: MT5 terminal through the bridge, no request beyond the M1 months a run already fetches (AC-7)]

## 9. Untrusted inputs

- 9.1 Strategy configs, including `stop_points` and `target_points` → validated against the type's parameter schema before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.2 Signal names and texts → written by strategy code, not by users, but checked for length and control characters (AC-37) and to be shown as text by the UI; data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** Every run fills on M1 bars: an order placed at step `T` is first considered on the first M1 bar opening at or after `T`, whatever the strategy's timeframes (founder, 2026-12-09; `backtester/main-spec` 4.5.3). This replaces `B1-strategy-sdk` D-4, which filled on the lowest strategy timeframe; for timeframes built from M1 the first M1 open equals that bar's open, so market fills don't change. Why: a stop loss or take profit checked on H4 or D1 bars loses the order of prices inside them; M1 is already cached for every run. Rejected: a per-run choice of the fill timeframe — two fill models to keep correct for a speed gain no run needs yet.
- **D-2** One same-bar rule, `worst_case` on M1 (founder, 2026-12-09; B1.24 rewritten): each M1 bar is processed in the fixed order of AC-29, so the stop loss comes before the take profit and a fill inside a bar, a scale-in included, can take its stop but not its target in that bar (founder, 2026-12-09); a trade the rule decided is flagged `ambiguous`. Why: strategy source §8 and §14.3 ask for the conservative scenario with a flag; looking inside an M1 bar needs ticks (B5.3). Rejected: `lower_timeframe` as a per-run option — with M1 fills there is no lower timeframe in the cache.
- **D-3** A run holds at most one position, long or short. An entry in its direction adds to it at a volume-weighted average price (scale-in); `close` with a volume closes part of it; an entry against it is rejected (founder, 2026-12-09: scale-in stays available). This changes `B1-walking-skeleton` AC-27. Why: some strategies may scale in, while one net position keeps trades, stops and results simple; refusals become records, as a real broker's are. Rejected: hedging, a position per order as on the MT5 demo account — no strategy needs opposite positions, and trades and R would split per order; refusing scale-in — the founder wants it available. *Replaced by B1-independent-positions D-1, 2026-12-17, for `account.mode` `hedging`; `netting`, the default, keeps this decision.*
- **D-4** A trade is one position from its first fill until it is flat; partial exits and scale-ins are its fills in `orders.parquet`, and its row holds averages and sums (AC-40). Why: win rate, average R and the trade list count round trips (`backtester/main-spec` 3.4.2, BTS-1.8); a trade with one entry and one exit keeps the meaning of every column. Rejected: one row per exit fill — a trade closed in two parts would count as two wins.
- **D-5** A signal is an event the strategy records with `signal(name, price, text)` when one of its rules fires; the engine adds no signals of its own. A trade signal of a signal run stays built from the entry order (`backtester/main-spec` D-5); the glossary now names both (founder, 2026-12-09). Why: the founder debugs a run against the strategy's rules, such as a level crossed or a warning reset, and these differ per strategy. Rejected: a signal per entry order — shows nothing the orders table doesn't, and misses rules that place no order.
- **D-6** Gaps fill at the open: a stop or stop loss passed by the open fills there, worse than its price; a limit or take profit passed by the open fills there, better than its price; inside a bar an order fills exactly at its price. No slippage until `B1-costs-margin`. Why: the open is the first price after the gap; strategy source §8 says a stop doesn't guarantee its level. Rejected: filling limits at their price after a gap — gives away price the run had.
- **D-7** No run time target or timeout in B1 (founder, 2026-12-09). `bt run` prints progress per month, and the 5-year M1 run of AC-58 is measured once on the server; the job timeout of B4.9 is set from that measure. This replaces the 3-minute target of `backtester/main-spec` 4.5.6, updated to match. Why: the founder needs to see a run isn't stuck, not a speed limit; a guessed limit would fail runs for no reason. Rejected: the 3-minute target — no requirement set it.
- **D-8** `sample_ma_cross` gains `stop_points` and `target_points`, default 0, and records `cross up` and `cross down` signals; its version stays 1, because with the defaults its prices, results and metrics don't change (AC-44); only a fill time moves to the open of the M1 bar it filled on where that hour's first minutes have no M1 bar (17 of 547 hours of EURUSD 2025-10, mostly the 21:00 UTC rollover; founder, 2026-12-09). Why: its configs then exercise stops, targets and signals on the server and in the golden test; `B1-strategy-sdk` D-8 bumps a version only when results change. Rejected: a second sample type — one more type to keep, only for tests.
- **D-9** A position has one stop loss and one take profit; an entry order's `sl` and `tp` set them when it fills, `set_stops` changes them, and a stop or target closes the whole position. Why: `margin_zone_e50` sets one stop and target per trade, and per-fill stops would split one position into several. Rejected: stops per fill — needs a position per fill (D-3).
- **D-10** The golden test of a type runs a committed case and compares `trades.parquet` and `metrics.json` with the expected result stored for the type's version; a new version's result is written by a command that never overwrites an existing version's (AC-45–AC-48). This settles how `B1-strategy-sdk` D-8 is enforced. Why: a changed result with the same version fails `./check.sh`, and a version cannot be given a new result quietly. Rejected: regenerating expected results on demand — a logic change would pass by rewriting them. *Replaced in part by B1-costs-margin D-9, 2026-12-09: expected results are kept per type version and engine version.*
- **D-11** At the end of a run, a pending order whose `expires` is at or before the end of the `--to` broker day is recorded expired at `expires`; only orders still live after that are cancelled `end_of_run` (AC-33; founder, 2026-12-09). Why: with an expiry in a data gap after the run's last M1 bar, a run to `d` cancelled the order `end_of_run` while a run with a later `--to` recorded it expired at a time inside `d`, so AC-55 failed (found by the property test of AC-51); no M1 bar is left before such an expiry, so the order's outcome is already known from `d`'s bars. Rejected: leaving such rows out of AC-55's comparison — the same order would end differently depending on `--to`.

## 11. Open questions

_None._
