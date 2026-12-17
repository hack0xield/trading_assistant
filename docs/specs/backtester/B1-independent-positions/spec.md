# B1: Independent positions: hedging account mode, positions with their own stops and tags

- Status: done
- Stage: `B1.39` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-execution` D-3, in part (D-1: in `hedging` mode each entry fill is its own position)
- Changed later: B1-atr-zone-e50-variant-d (2026-12-18, after this spec was done): AC-2

## 1. Problem and motivation

- 1.1 A run holds one net position (`B1-execution` D-3, 3.7). A second fill in its direction joins it at the average price and its stop loss and take profit replace the position's; a fill against it is rejected `opposite_position`.
- 1.2 The founder's `atr_zone_e50` revision 2, "Variant D", places a limit on every signal and keeps each fill as its own position with its own stops; up to 9 were open at once in the reference run (`docs/strategies/atr_zone_e50/README.md` 1.7, 3.27–3.33, 9.1). With `direction: both`, a new zone replaces the active one while older zones' positions keep running, so a long and a short can be open together. D-3's premise, "no known strategy needs it", no longer holds.
- 1.3 Live runs already put each fill on the hedging demo account as its own MT5 position, but treat the run's MT5 positions as one net position (`B3-live-runner` AC-17, AC-18).
- 1.4 The user is the admin (the founder), who backtests Variant D and later runs it live on the demo account, and reads which zone or signal each position came from.

## 2. Goals

- 2.1 A `hedging` account mode where each entry fill opens its own position, long and short together, each with its own stop loss, take profit, costs, margin, tag and trade record (D-1, D-2).
- 2.2 The strategy sees all open positions and closes, partly closes or changes the stops of one by its ID (D-3, D-4); the shared exits act per position.
- 2.3 `netting`, the default, keeps today's behaviour and results exactly (D-6).
- 2.4 Hedging runs report the most positions open at once and the peak open risk (D-7).
- 2.5 Live hedging runs map each position to one MT5 position, through restarts and the drift check (D-8).

## 3. Non-goals

- 3.1 A cap on the number of open positions (`max_positions`, README 9.1) — dropped by the founder, 2026-12-17 (D-2): MT5 has none, so a live run could only close excess fills at market. A strategy limits itself by reading `positions` and `orders`; "variant B" (2 positions) belongs to the `atr_zone_e50` change.
- 3.2 The `atr_zone_e50` changes: the anchor-update filter, the D configs and D's replay. They come in a later change to `B1-atr-zone-e50` that uses this spec.
- 3.3 MT5 order features no strategy needs: Stop Limit orders, Close By, a netting reversal (an opposite order flipping the position), the expiry modes "Today" and "specified day", stops level and freeze level.
- 3.4 MT5's reduced margin for opposite positions: margin is charged in full on both sides (AC-21).
- 3.5 Stop-out (`B1-costs-margin` 3.2) and cancelling a limit when a price is touched inside the bar (atr_zone_e50 README 6.2).
- 3.6 The two new metrics for netting runs: their files stay as they are (D-6).
- 3.7 A close-all call: a strategy loops over `positions`.
- 3.8 The tag in the MT5 order comment: the comment keeps the run ID (`B3-live-runner` AC-25); the tag lives in the run's records.
- 3.9 Hedging for `margin_zone_e50` and `atr_zone_e50`: they stay netting-only until their own changes (D-4).
- 3.10 A golden case for hedging: the property tests (AC-49) and the server runs (AC-51, AC-52) cover it; `sample_ma_cross` keeps its one golden case.

## 4. User stories

- 4.1 As the admin, I run a hedging config where every signal places a tagged limit; the trades table lists overlapping trades, each with its own stops and the tag of its zone, and the summary shows how many positions were open at once and the peak open risk.
- 4.2 As the admin, I deploy while a hedging live run holds three MT5 positions; after the restart the strategy sees the same three positions with their IDs, tags and stops.

## 5. Acceptance criteria

### Account mode

- **AC-1** The `bt run` config's `account` object shall accept `mode`, `netting` or `hedging`, default `netting`, and each type's config JSON Schema shall give it a description, its default and its allowed values (D-1, D-2). (covers `B1.39`)
- **AC-2** WHEN a config without `account.mode`, or with `netting`, runs on the same cached bars, period and seed as the code before this spec, its `trades.parquet` and `orders.parquet` columns from before this spec, `signals.parquet` and `metrics.json` shall equal that code's, every golden test shall pass against its existing expected result, and the engine version shall be unchanged (D-6). (covers `B1.39`) *Changed after this spec was done, by B1-atr-zone-e50-variant-d AC-4 (D-5), 2026-12-18: the `signals.parquet` texts of `atr_zone_e50` differ from that code's by the anchor update number: `v<version> u<update>: <outcome>`; its trades and `metrics.json` are unchanged.*
- **AC-3** IF a config sets `account.mode` `hedging` for a type that does not declare hedging support, THEN `bt run` shall exit 1 with `<config file>: account.mode: <type> does not support hedging`, make no bridge request and write no run folder (D-4). (covers `B1.39`)

### Strategy context

- **AC-4** The strategy context shall offer `positions`: the open positions, oldest first, each with its `id`, side, volume, average entry price, time of its first fill, `sl`, `tp` and `tag`; in `netting` mode it shall hold the one open position or none (D-3). (covers `B1.39`)
- **AC-5** The simulated broker shall give a position the order ID of the entry order whose fill opened it as its `id` (D-3). (covers `B1.39`)
- **AC-6** The market, limit and stop order calls of `B1-execution` AC-1 shall take an optional `tag`, and an order's tag shall be the `tag` of the position its fill opens. (covers `B1.39`)
- **AC-7** IF a `tag` is empty, over 40 characters **[P]** or holds a control character, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.39`)
- **AC-8** WHERE `account.mode` is `hedging`, IF the strategy reads `position`, THEN the run shall fail as a strategy error does (`B1-strategy-sdk` AC-13), with an error that names `positions` (D-4). (covers `B1.39`)
- **AC-9** The context's `close` and `set_stops` shall take an optional `position`, the ID of an open position; WHERE `account.mode` is `hedging`, IF either is called without it, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder (D-3). (covers `B1.39`)
- **AC-10** IF `close` or `set_stops` gives a `position` that is not an open position at the step time, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.39`)

### Fills in hedging mode

- **AC-11** WHERE `account.mode` is `hedging`, WHEN an entry order fills, the simulated broker shall open a new position with the order's volume, fill price, `sl`, `tp` (none where the order gives none) and tag, and leave every other position as it was (D-1). (covers `B1.39`)
- **AC-12** WHERE `account.mode` is `hedging`, the simulated broker shall fill an entry order whatever positions are open, in either direction, and never reject one with reason `opposite_position` (D-1). (covers `B1.39`)
- **AC-13** WHERE `account.mode` is `hedging`, WHEN a `close` fills, the simulated broker shall close its `volume`, or the whole volume when it gives none, of the position it names, at the prices of `B1-execution` AC-19 and AC-20, and change no other position. (covers `B1.39`)
- **AC-14** WHERE `account.mode` is `hedging`, IF the position a `close` names has closed before the `close` fills, THEN the simulated broker shall record the `close` as rejected with reason `no_position`; IF its volume is above that position's, THEN with reason `volume_exceeds_position`. (covers `B1.39`)
- **AC-15** WHERE `account.mode` is `hedging`, WHEN the strategy calls `set_stops`, the simulated broker shall replace the stop loss and take profit of the position it names only, or leave them and record the change as rejected `invalid_stops` where `B1-execution` AC-28 says so for that position. (covers `B1.39`)
- **AC-16** WHERE `account.mode` is `hedging`, WHEN a position's stop loss or take profit fills, the simulated broker shall close that position only, as `B1-execution` AC-13 and AC-23 say for one position. (covers `B1.39`)

### Same-bar rule with several positions

- **AC-17** WHERE `account.mode` is `hedging`, the simulated broker shall process each M1 bar in the order of `B1-execution` AC-29 applied to every position: (1) at the open, the stop losses and take profits the open reaches, then market orders and `close` in the order placed, then pending orders the open reaches; (2) inside the bar, the stop loss of every open position, then pending orders the bar reaches, nearest the open first, each new position closing at its own stop loss if the bar reaches it, then the take profit of every position not opened inside this bar; within each part, positions in ID order (D-5). (covers `B1.39`)
- **AC-18** WHERE `account.mode` is `hedging`, the simulated broker shall set a trade's `ambiguous` to true only when its own position's levels leave the order open: its stop loss and take profit both reached in one M1 bar, its entry inside a bar that also reaches its own stop loss or take profit, or another order of its entry order's `oco` group reached in its entry bar (D-5). (covers `B1.39`)
- **AC-19** WHERE `account.mode` is `hedging`, the fill or exit of one position shall not change another position's trade, its `ambiguous` flag included (D-5). (covers `B1.39`)
- **AC-20** WHERE `account.mode` is `hedging`, WHEN the run's last step is done, the simulated broker shall close every open position as `B1-strategy-sdk` AC-21 says, oldest first, each as its own trade with exit reason `end_of_run`. (covers `B1.39`)

### Costs and margin

- **AC-21** WHERE `account.mode` is `hedging`, the simulated broker shall take equity as the balance plus the floating result of every open position (`B1-costs-margin` AC-15), and used margin as the sum of each position's margin at its own entry price (`B1-costs-margin` AC-13), long and short counted in full (D-1). (covers `B1.39`)
- **AC-22** WHERE `account.mode` is `hedging`, WHEN a broker day ends, the simulated broker shall charge each open position its own swap on its own open volume, as `B1-costs-margin` AC-9 and AC-10 say for one position. (covers `B1.39`)

### Shared exits

- **AC-23** WHERE `account.mode` is `hedging`, the exit parts of `B1-shared-parts` AC-20–AC-28 shall act on each open position on its own: its best price and favourable move from the bars since its own first fill, the time stop, partial close and break-even at most once per position, the trailing stop per position, each through `close` and `set_stops` naming that position. (covers `B1.39`)

### Records

- **AC-24** WHEN a run finishes, `orders.parquet` shall hold, besides the columns of `B1-execution` AC-34, `position_id` and `tag`: in `hedging` mode `position_id` is the position an event opened (an entry's `filled`), closes or changes (a `close` order's events, type `position` events), and null for other events; in `netting` mode it is null; `tag` is the order's tag on an entry order's events, the position's tag on type `position` events, and null otherwise. (covers `B1.39`)
- **AC-25** WHEN a run finishes, `trades.parquet` shall hold, besides its columns from before this spec, `position_id` (the position's ID in `hedging` mode, null in `netting` mode) and `tag` (the tag of the order whose fill opened the position, or null), with one row per position, in the order the positions closed (D-6). (covers `B1.39`)

### Metrics

- **AC-26** WHERE `account.mode` is `hedging`, WHEN a run finishes, `metrics.json` shall hold `max_open_positions`: the largest number of positions open on one M1 bar, a position counting on every M1 bar from the bar of its first fill to the bar of its last exit, both included, the bar of an `end_of_run` exit being the run's last M1 bar (D-7). (covers `B1.39`)
- **AC-27** WHERE `account.mode` is `hedging`, WHEN a run finishes, `metrics.json` shall hold `peak_open_risk_usd`: the largest, over M1 bars, of the sum over the positions counted on that bar (AC-26) of `max(0, (average entry price − stop loss) × direction) × contract size × open volume`, with the stop loss and volume each position holds at the end of that bar or, on the bar of its last exit (for `end_of_run`, the run's last M1 bar, AC-26), just before that exit, rounded to cents; 0 when the run has no trade (D-7). (covers `B1.39`)
- **AC-28** WHERE `account.mode` is `hedging`, IF a position counted on any M1 bar holds no stop loss on that bar, THEN `peak_open_risk_usd` shall be null (D-7). (covers `B1.39`)
- **AC-29** WHERE `account.mode` is `hedging`, WHEN a run finishes, `bt run` shall print, after the `costs:` line of `B1-costs-margin` AC-21, `positions: max open <n>, peak open risk <x> USD`, with `—` for a null risk. (covers `B1.39`)

### API and run viewer

- **AC-30** WHEN `GET /api/v1/runs/{run_id}/trades` or `GET /api/v1/runs/{run_id}/orders` answers, each trade of the trades answer shall also hold `position_id` and `tag`, and the orders answer shall also hold the lists `position_id` and `tag`, with null values for runs stored before this spec. (covers `B1.39`)
- **AC-31** WHEN `GET /api/v1/runs/{run_id}/summary` or `GET /api/v1/runs/compare` answers, the `metrics` of the summary and of each run of the comparison shall also hold `max_open_positions` and `peak_open_risk_usd` from `metrics.json`, null where the run has none. (covers `B1.39`)
- **AC-32** WHERE a run's metrics hold `max_open_positions`, the run viewer shall show after the key stats of `B2-run-panels` AC-17 Max open positions and Peak open risk (USD, with `—` for null), formatted by `DESIGN.md` Do's. (covers `B1.39`)
- **AC-33** WHERE any trade of a run has a `position_id` or a `tag`, the Trades tab shall show the columns Position and Tag after the exit reason, `—` for a null value; WHERE any order row has one, the Orders tab shall show them after the reason. (covers `B1.39`)
- **AC-34** WHEN a hedging run's trades overlap in time, the chart shall draw each trade's entry, exit, joining line and initial stop loss and take profit lines from that trade's own values, as `B2-run-viewer` AC-30 and AC-31 and `B6-crowded-markers` AC-1–AC-3 say. (covers `B1.39`)
- **AC-35** The labels this spec adds to the run viewer and the Runs page shall come in English and Russian by the language switch; values stay as they come. (covers `B1.39`)
- **AC-36** WHEN a run that sends signals records an order event, the `order` of its `trade_signal` event (`B3-live-events` AC-17) shall also hold the event's `position_id` and `tag`. (covers `B1.39`)

### Live and signal runs

- **AC-37** WHERE a live run's `account.mode` is `hedging`, WHEN one of its entry orders fills on MT5, the run shall hold it as its own position, with the order's ID and tag and MT5's fill price, stop loss and take profit, backed by that one MT5 position (D-8). (covers `B1.39`)
- **AC-38** WHERE a live run's `account.mode` is `hedging`, WHEN its strategy closes all or part of a position, the run shall close that volume of that position's MT5 position only. (covers `B1.39`)
- **AC-39** WHERE a live run's `account.mode` is `hedging`, WHEN its strategy changes a position's stops, the run shall set the new levels on that position's MT5 position only. (covers `B1.39`)
- **AC-40** WHERE a live run's `account.mode` is `hedging`, WHEN MT5 closes one of the run's positions (stop loss, take profit or by hand), the run shall record that position's trade from MT5's deals, as `B3-live-runner` AC-20 says, and keep every other position open. (covers `B1.39`)
- **AC-41** WHERE a live run's `account.mode` is `hedging`, WHEN it resumes after a restart, each MT5 position of the run that is still open shall be the same position with the same ID, tag, stop loss and take profit, and each one MT5 closed while the run was down shall get its own trade with MT5's price and time. (covers `B1.39`)
- **AC-42** WHERE a live run's `account.mode` is `hedging`, IF a resumed run finds an MT5 position with its magic number that no record of the run names, THEN it shall adopt it as a new position with a new ID and no tag. (covers `B1.39`)
- **AC-43** WHERE a live run's `account.mode` is `netting`, the run shall act on MT5 as `B3-live-runner` AC-16–AC-18 say. (covers `B1.39`)
- **AC-44** WHERE a signal run's `account.mode` is `hedging`, WHEN the signal run and the engine run the same config over the same M1 bars, they shall record the same orders, fills and trades, as `B3-live-runner` AC-24 says. (covers `B1.39`)
- **AC-45** WHERE a run's `account.mode` is `hedging`, the drift check shall treat each position open at the cut-off as `B3-drift-check` AC-26 treats the open position: paired or unpaired by its entry, exit `open`, and out of every P&L sum and exit slippage average. (covers `B1.39`)

### `sample_ma_cross`

- **AC-46** The type `sample_ma_cross` shall declare hedging support, with its version kept at 1 (D-9). (covers `B1.39`)
- **AC-47** WHERE `account.mode` is `hedging`, WHEN `sample_ma_cross` sees a cross that its filters and sizing allow, it shall place one market order in the cross's direction and close no open position (D-9). (covers `B1.39`)
- **AC-48** The committed config `strategies/sample_ma_cross/eurusd_m1_hedging.json` shall hold the settings of `eurusd_m1.json` with `account.mode` `hedging` **[P]**. (covers `B1.39`)

### Tests and deploy

- **AC-49** The property tests of `B1-execution` AC-51 and `B1-costs-margin` AC-26 shall also draw `account.mode` and, in `hedging` mode, random `position` arguments, and fail when any of `B1-execution` AC-52–AC-55, `B1-costs-margin` AC-6, AC-7, AC-14 and AC-19, or AC-50 of this spec does not hold. (covers `B1.39`)
- **AC-50** WHEN a hedging run finishes, the sum of its trades' volumes shall equal the sum of the volumes of its entry `filled` events, and its trade count the number of those events. (covers `B1.39`)
- **AC-51** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_m1_hedging.json --from 2025-01-01 --to 2025-03-31` shall exit 0 and print a `positions:` line with max open at least 2, and its trades shall include long and short trades whose times overlap. (covers `B1.39`, `ARCH-2.5`)
- **AC-52** WHEN `./deploy.sh server` has exited 0 and the EURUSD market is open, `bt live start strategies/sample_ma_cross/eurusd_m1_hedging.json --mode live` shall hold at least two MT5 positions of the run at once within 1 h, each with its own stop loss and take profit; after a second `./deploy.sh server` the run shall show the same positions with the same IDs; and after `bt live stop` it shall hold no MT5 order or position. (covers `B1.39`, `ARCH-2.5`)

### Open positions of a running run

- **AC-53** WHERE a live or signal run's `account.mode` is `hedging`, WHILE it is `running`, `GET /api/v1/runs/{run_id}` and the run's row in `GET /api/v1/runs` shall hold `position` null and `open_positions`: null while the run holds no position, else `count` (its open positions), `floating_usd` (the floating P&L of all of them together, USD) and `as_of` (UTC, `YYYY-MM-DDTHH:MM:SSZ`), as the run's account read them at its last stored bar of its lowest timeframe, as `B3-live-view` AC-17 reads `position` (D-10). (covers `B1.39`)
- **AC-54** The API shall answer `open_positions` null in `GET /api/v1/runs/{run_id}` and in each row of `GET /api/v1/runs` for every run that is not a `running` hedging live or signal run, netting runs included (D-10). (covers `B1.39`)
- **AC-55** WHEN `GET /api/v1/runs/{run_id}/summary` gets a valid `since` for a live or signal run, its `since` object (`B3-live-launcher` AC-36) shall also hold `open_positions`, as AC-53 and AC-54 give it now. (covers `B1.39`)
- **AC-56** WHEN an MCP client calls `list_live_runs`, each run it returns (`B3-live-launcher` AC-39) shall also hold `open_positions`. (covers `B1.39`)
- **AC-57** The v1 contract file shall hold `open_positions` on the run and in the summary's `since` object as additions (`B4-api` AC-33, ARCH-5.1) (D-10). (covers `B1.39`)
- **AC-58** WHERE a live or signal run's `account.mode` is `hedging`, WHILE it is `running`, the key stats shall show `Open P&L` where `B3-live-view` AC-18 places it: `open_positions.floating_usd` signed in USD with its colour and sign, then `<n> open` with `n` its `count`, in place of side, volume and price; or `—` and `Flat` while `open_positions` is null. (covers `B1.39`)
- **AC-59** WHERE a live or signal run's `account.mode` is `hedging`, WHILE it is `running`, the key stats shall show trades as `<closed> closed · <n> open` with `n` the `open_positions.count`, and `<closed> closed` while `open_positions` is null (`B3-live-view` AC-19). (covers `B1.39`)
- **AC-60** WHERE a `running` live or signal run's `account.mode` is `hedging`, its row in the Runs page's Live now table (`B3-live-view` AC-21, AC-22) shall show Trades as `<closed>` and `+ <n> open` with `n` the `open_positions.count`, and Open P&L, USD as `open_positions.floating_usd`; `<closed>` and `—` while `open_positions` is null. (covers `B1.39`)

## 6. Edge cases

- 6.1 Two positions on one side reach their stop losses in the same M1 bar → both close in that bar, in ID order (AC-17), each its own trade; neither is flagged unless its own levels say so (AC-18).
- 6.2 A position's take profit and a new limit fill inside one bar → the limit fills first, the take profit after (AC-17); with a tight account, the entry may be rejected `insufficient_margin` though the take profit would have freed margin: the worse outcome, not flagged (D-5).
- 6.3 A `close` placed for a position whose stop loss fills at the next bar's open → the stop loss fills first, the `close` is rejected `no_position` (AC-14), as `B1-execution` 6.6.
- 6.4 A strategy keeps a position ID after the position closed and calls `set_stops` with it → `bt run` exits 1 (AC-10).
- 6.5 An entry with no `sl` or `tp` in hedging → a position with none; it never takes another position's stops (AC-11); `peak_open_risk_usd` is null (AC-28).
- 6.6 A long and a short open together → each pays its own swap and full margin (AC-21, AC-22).
- 6.7 A partial close of one position → that position stays open with the rest at the same entry price; its trade row is written when it is flat (AC-13, AC-25).
- 6.8 A netting config with tagged orders → `tag` is filled, `position_id` null; results unchanged (AC-2, AC-24, AC-25).
- 6.9 A position that opens and closes on the same M1 bar → counted on that one bar (AC-26).
- 6.10 A stop with `--keep-positions` → each MT5 position left open with its own stops and recorded (`B3-live-runner` AC-29).
- 6.11 Runs stored before this spec → no new columns or metrics; the API answers null, in summaries and comparisons alike (AC-30, AC-31); the viewer shows neither the columns nor the stats (AC-32, AC-33).
- 6.12 Many positions on the demo account at once (a M1 config opens one per cross) → margin is checked per fill as in backtests (AC-21) and by MT5 itself (`B3-live-runner` D-6).
- 6.13 A config whose lowest timeframe is above M1, with a position opened inside that timeframe's last bar → its `end_of_run` exit carries that bar's open time (`B1-strategy-sdk` AC-21), before its first fill; it still counts from the bar of its first fill through the run's last M1 bar, with the stop loss and volume it holds there (AC-26, AC-27). On M1 configs the two bars are the same.
- 6.14 A running hedging run holding a long and a short whose floating results cancel → Open P&L `0.00` with `2 open`, never `Flat` (AC-58); `Flat` only once `open_positions` is null.
- 6.15 A client that reads only `position` (written before this spec) on a running hedging run → reads null; `open_positions` holds the run's positions (AC-53, D-10).

## 7. Non-functional requirements

- 7.1 Determinism: positions in ID order within each part of a bar (AC-17); reruns give equal files (`B1-walking-skeleton` AC-31).
- 7.2 Compatibility: netting runs, existing configs, golden results and replays unchanged (AC-2); the API only adds fields (AC-30, AC-31, AC-36, AC-53–AC-57), and a netting run's `position` stays as `B3-live-view` AC-17 gives it.
- 7.3 Load on the terminal: none added for backtests; a hedging live run reads and writes only its own MT5 positions, as today (`B3-live-runner` 7.2).

## 8. Inputs (provenance)

- 8.1 M1 bars of the run's symbol and period — [reused: `B1-market-data` AC-1, AC-2]
- 8.2 Strategy configs and the account settings — [deterministic: the run's config file]
- 8.3 Instrument specs: contract size, margin and swaps — [reused: `B1-reference-data` AC-32]
- 8.4 Positions, trades, order events and the two metrics — [deterministic: computed by the engine from the inputs above]
- 8.5 The run's MT5 orders, positions and deals in live runs — [external: MT5 via the bridge, the reads and writes of `B3-live-runner` 8.6, no new request kind]
- 8.6 Variant D's reference figures for the metric definitions — [reused: `docs/strategies/atr_zone_e50/README.md` 3.32, 3.33]
- 8.7 A running hedging run's open position count and their floating P&L — [reused: `B3-live-view` AC-17, the reads the run already makes of MT5 or its simulated broker (`B3-live-runner` AC-22)]

## 9. Untrusted inputs

- 9.1 Order tags → written by strategy code, not by users, but checked for length and control characters (AC-7) and shown as text by the UI; data, never instructions: never run, followed or shown unescaped.
- 9.2 Config values (`account.mode`) → validated against the config schema before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.3 MT5 position tickets and comments in live runs → matched to the run's records by magic number and ticket only (`B3-live-runner` 9.1); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** Two account modes. `netting`, the default, keeps `B1-execution` D-3: one position, scale-in, `close` with a volume, opposite entries rejected. `hedging` makes each entry fill its own position with its own stops, costs, margin (in full on both sides) and trade; longs and shorts may be open together (founder, 2026-12-17). This replaces `B1-execution` D-3 for `hedging` mode. Why: Variant D keeps each fill with its own stops, and the MT5 demo account is hedging; keeping `netting` keeps every existing result and the scale-in the founder asked for. Rejected: hedging for every run — changes every stored result and drops scale-in; a per-type switch — the mode belongs to the run's account, as on MT5.
- **D-2** The mode is `account.mode`; there is no engine cap on the number of positions (founder, 2026-12-17). Why: the mode is an account property; MT5 has no per-strategy position limit, so an engine cap would hold in backtests but in live runs only by closing excess fills at market, while a strategy that reads `positions` and `orders` and places nothing when full behaves the same in both. Rejected: `max_positions` in `account` or `risk` with fills beyond it rejected — the live/backtest gap above.
- **D-3** A position's ID is the order ID of the entry that opened it, in every run kind; `positions` lists the open ones, and `close` and `set_stops` name one by `position`, required in `hedging` mode. Why: MT5 hedging numbers a position by the ticket of the order that opened it, so the strategy already knows the ID when it places the order, and a backtest has no tickets. Rejected: MT5 tickets — none in backtests and signal runs; a separate position counter — the strategy could not tie a fill to its order.
- **D-4** A type declares whether it supports hedging, and in `hedging` mode reading `position` fails the run. Why: a type written for one net position (a close of "the" position, stops for "the" position) would act wrongly on several, so it must fail loudly. Rejected: `position` giving the oldest open position — wrong decisions with no error.
- **D-5** The same-bar rule applies per position: within each part of an M1 bar positions go in ID order, every stop loss before any take profit, and a trade is flagged `ambiguous` only by its own levels. Why: positions are independent, so another position's fill does not make a trade's outcome uncertain; the only links are margin and balance, where the fixed order already takes the worse side. Rejected: flagging every trade touched in a bar where another position filled — flags without a doubt about the trade itself.
- **D-6** Netting runs write the same files as before: the new trade and order columns are null in them unless a tag is set, `max_open_positions` and `peak_open_risk_usd` are written for hedging runs only, and the engine version stays (founder, 2026-12-17: existing configs give the same results, existing tests and replays pass unchanged). Why: the golden test reads a missing and a null column alike, so every existing expected result still holds. Rejected: the two metrics for every run — every golden result would be rewritten under a new engine version for figures that are trivial with one position.
- **D-7** `max_open_positions` and `peak_open_risk_usd` count each position on every M1 bar from its entry bar to its exit bar, both included, as the founder's tester does (README 3.33), an `end_of_run` exit counting on the run's last M1 bar (founder, 2026-12-17: its stamp can precede the entry on a config above M1); a position's risk is its loss to the stop loss it holds on that bar, at least 0, so a stop moved to break-even counts 0; any counted position with no stop loss makes the peak open risk null (founder, 2026-12-17). Why: matches the reference figures of README 3.32 for fixed stops, and states the risk the account carried when stops move. Rejected: the initial stop loss — overstates the risk after a trailing stop or break-even; counting a position without a stop as 0 — hides unlimited risk.
- **D-8** A hedging live run backs each position with one MT5 position: closes and stop changes touch only that MT5 position, and a restart matches MT5 positions to the run's positions by ticket, adopting an unknown one of the run as a new position. Netting live runs act as `B3-live-runner` D-3 says (combined, oldest first). Why: the demo account already keeps each fill as its own position, and per-position stops then act on MT5 ticks as in `B3-live-runner` D-3. Rejected: a hedging run mapped onto a combined MT5 position — impossible with stops per position.
- **D-9** `sample_ma_cross` supports hedging: in `hedging` mode each allowed cross opens a position and closes none, so positions end by their stops, the exit parts or the end of the run; its version stays 1, since netting configs do not change (founder, 2026-12-17). Why: the stage needs a type that exercises hedging in the property, server and live checks before `atr_zone_e50` D exists, and `sample_ma_cross` is the test type (`B1-shared-parts` D-9). Rejected: no hedging type until the `atr_zone_e50` change — this item could not be checked on the server on its own; a new demo type — one more type to keep.
- **D-10** A running hedging run's open positions are the field `open_positions` (count, their floating P&L together, the time it was read) of `GET /api/v1/runs/{run_id}`, of the run's row in `GET /api/v1/runs` and of the summary's `since`, and its `position` is null; every other run answers `open_positions` null **[P]** and keeps `position` as `B3-live-view` D-4 says (founder, 2026-12-17). It is an addition to the v1 contract, which `implement` rewrites (ARCH-5.1). Why: a hedging run holding three positions would otherwise show `Flat`; a count and one sum are what the key stats, Live now and the morning brief show, and a netting run's answer only gains a field. Rejected: `position` as the oldest or a net position — a long and a short together have no one side, volume or price; a list of every position — more than any screen or the brief shows; `open_positions` left out for other runs — a field that comes and goes, where null keeps one shape.

## 11. Open questions

_None._
