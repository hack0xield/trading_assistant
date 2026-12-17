# B1: Strategy SDK: interface, configs, parameter schemas, multi-timeframe runs and chart elements

- Status: done
- Stage: `B1.13`, `B1.15`, `B1.16`, `B1.17`, `B1.18`, `B1.34`, `B1.35` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-minimal-chart` D-2 (D-11)
- Changed later: B1-execution (2026-12-09, after this spec was done): AC-11, AC-19, D-4
- Changed later: B1-costs-margin (2026-12-09, after this spec was done): 3.7, AC-1, AC-11
- Changed later: B1-mz-e50-core (2026-12-10, after this spec was done): AC-11
- Changed later: B1-shared-parts (2026-12-11, after this spec was done): 3.2, AC-1, AC-11, D-5
- Changed later: B2-run-viewer (2026-12-11, after this spec was done): AC-41
- Changed later: B4-api (2026-12-13, after this spec was done): D-7
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-11

## 1. Problem and motivation

- 1.1 The walking skeleton's strategy interface is a stopgap: one `on_bar` hook, one symbol and one timeframe per run, a flat config, parameters without categories or ranges anyone outside the code can read, and lines recorded by name with no declaration (`B1-walking-skeleton` 3.2, `B1-minimal-chart` D-2).
- 1.2 The founder's first strategy, `margin_zone_e50`, needs two timeframes at once: the ZigZag on H4 and entries on the daily close, both closing at 00:00 server time and handled in one step in a fixed order (strategy source rev 1 §2, §8). Its chart has levels, zones and markers, and a ZigZag candidate whose value changes after the strategy used it (BTS-1.32, BTS-1.33).
- 1.3 The control panel (BTS-1.38), the API and MCP (B4.1, B4.5) need each type's parameters with a category, a description, a default and an allowed range, as JSON Schema (B1.17).
- 1.4 The user is the admin (the founder), who writes strategy types with Claude and configs by hand, and later the trader through the assistant, who sets parameters within their ranges. Every later B1 block (execution, costs, the first strategy) builds on this interface, so it is settled now.

## 2. Goals

- 2.1 The final strategy interface: `setup` once, `on_step` once per close time, and a context that is the strategy's only window on the run, with nothing that tells backtest from live or signal mode (D-2).
- 2.2 Multi-timeframe runs: several timeframes of one instrument, built from the same M1 bars, merged into steps so no bar is seen before it closes (D-3, D-4).
- 2.3 The config format `strategies/<type>/<name>.json` with instruments, timeframes, period, risk, costs, datasets and parameters (D-5).
- 2.4 Parameter schemas with description, category, default and range, checked by `./check.sh` and exported as JSON Schema through `GET /api/v1/strategy-types` (D-6, D-7).
- 2.5 Type versions as integers, recorded with every run (D-8).
- 2.6 Chart elements of four kinds declared by each type, recorded per step with the value used and, where it differs, the final value (D-9–D-11).
- 2.7 `sample_ma_cross` moved to the new interface with unchanged results, and deployed (AC-10, AC-44).

## 3. Non-goals

- 3.1 `B5.8` — multi-symbol runs moved out of B1.15 (founder, 2026-12-08, D-1). A config's `instruments` list holds exactly one symbol until then.
- 3.2 `B1.14`, `B1.19` — shared indicators and how they report used and final values, sizing modes other than fixed lots, the session filter with the config's `sessions` key, and `bt new-type` belong to `B1-shared-parts` and `B1-mz-e50-core`. Adding `sessions` later is a new optional key, so existing configs stay valid. *Changed after this spec was done, by B1-shared-parts D-4, 2026-12-11: the session filter is the parameter `session` in `params`; there is no `sessions` key.*
- 3.3 `B1.20`, `B1.24`, `B1.33`, `B1.36` — order types other than market, M1 execution, the same-bar rule, order and signal records, and the golden test that enforces a version bump (D-8) belong to `B1-execution`. Pending orders on the chart (BTS-1.32) come from those order records, not from element declarations (D-9).
- 3.4 `B2.2`, `B2.6` — drawing zones, markers and final values, the legend, and a run header that shows every timeframe belong to `B2-run-viewer`. This spec changes no UI; the chart keeps drawing line and level values (AC-41).
- 3.5 `B4.1`, `B4.5`, `B4.16` — tiers and configs in the strategy types list, MCP tools and the launcher form belong to `B4-api`, `B4-mcp` and `B4-launcher`.
- 3.6 `B1.27` — rerunning a run from its record, including runs whose record holds the old flat config, belongs to `B1-run-store`.
- 3.7 Later: elements in their own pane below the price chart (BTS-1.34 says "by default" on the price chart), colours per element, an account balance or currency in the config (`backtester/main-spec` 3.4.2), a description per config. *Changed after this spec was done, by B1-costs-margin AC-2 (D-5), 2026-12-09: the config takes an account balance (and leverage); the currency stays USD.*

## 4. User stories

- 4.1 As the admin, I write `strategies/margin_zone_e50/eurusd_c.json` with `"timeframes": ["H4", "D1"]`, and the strategy gets the H4 bar and the daily bar closing at 00:00 server time in one call, the H4 bar first.
- 4.2 As the admin, I open `GET /api/v1/strategy-types` and see each type's parameters grouped by category with defaults and ranges, which the launcher and the assistant will use.
- 4.3 As the admin, I open a run's chart and later see the ZigZag candidate the strategy used at each step next to the final ZigZag (drawn by `B2-run-viewer` from what this spec stores).

## 5. Acceptance criteria

### Config format

- **AC-1** The `bt run` config shall be a JSON object with the keys `type` (a strategy type id), `instruments` (a list of plain symbols), `timeframes` (a list of `M1`, `M5`, `M15`, `M30`, `H1`, `H4` or `D1`), `costs` (an object with `spread_points`, an integer of at least 0) and `params` (the type's parameters, each with its default), and the optional keys `risk` (an object with `volume`, lots above 0, default 1.0), `period` (an object with `from` and `to`, each `YYYY-MM-DD`) and `datasets` (as `B1-reference-data` AC-21) (D-5). (covers `B1.16`, `BTS-1.7`) *Changed after this spec was done, by B1-costs-margin AC-1, AC-2, 2026-12-09: `costs` also takes `"bar"` for `spread_points`, and `min_spread_points`, `commission_per_lot` and `slippage_points`; an optional `account` takes `balance` and `leverage`.* *Changed after this spec was done, by B1-shared-parts AC-13 (D-2), 2026-12-11: `risk` also takes `mode` (`fixed`, `percent`, `money`) with `percent` or `money`.*
- **AC-2** IF a config has a key AC-1 does not name (the old `symbol`, `timeframe`, `volume` and `spread_points` included), lacks a required key, or holds a value of the wrong type or out of its range, THEN `bt run` shall exit 1 with one line `<config file>: <field path>: <message>` and make no bridge request. (covers `B1.16`, `B1.17`, `BTS-1.7`)
- **AC-45** WHEN a config gives a whole number with a zero fraction (`10.0`) where AC-1 or the type's parameter schema asks for an integer, `bt run` shall accept it as that integer and store it as an integer in `record.json` (D-14). (covers `B1.16`, `B1.17`)
- **AC-3** IF `instruments` does not hold exactly one symbol, THEN `bt run` shall exit 1 with `<config file>: instruments: one instrument per run; multi-symbol runs come with B5.8` **[P]** (D-1). (covers `B1.16`)
- **AC-4** IF `timeframes` is empty, holds a timeframe twice, or breaks its type's rule on timeframes, THEN `bt run` shall exit 1 with `<config file>: timeframes: <message>`; `sample_ma_cross` accepts exactly one timeframe. (covers `B1.15`, `B1.16`)
- **AC-5** WHERE a config has `period`, WHEN `bt run` runs without `--from` or without `--to`, it shall take the missing bound from `period` (D-5). (covers `B1.16`)
- **AC-6** IF neither the command line nor the config's `period` gives a bound, THEN `bt run` shall exit 1 with `no --from: give it on the command line or in the config's period` (or the same with `--to`) and make no bridge request. (covers `B1.16`)
- **AC-7** IF a file under `backtester/strategies/` is not at `strategies/<type>/<name>.json` with `<type>` equal to its `type` key and `<name>` matching `^[a-z0-9][a-z0-9_]*$`, or fails AC-1–AC-4, THEN `./check.sh` shall fail and name the file. (covers `B1.16`, `BTS-1.7`)
- **AC-8** The committed config `strategies/sample_ma_cross/eurusd_h1.json` shall be in the format of AC-1, with `EURUSD`, `H1`, volume 1.0, 10 spread points, `fast` 10 and `slow` 30. (covers `B1.16`)

### Strategy interface

- **AC-9** The engine shall call a strategy's `setup(ctx)` once before the first step and its `on_step(ctx, closed)` once per step (AC-15), and call no other strategy method (D-2). (covers `B1.13`, `BTS-1.6`)
- **AC-10** WHEN `bt run` runs `strategies/sample_ma_cross/eurusd_h1.json` on the same cached bars, dataset versions, period and seed as the code before this spec, its `trades.parquet` and `metrics.json` shall be byte-identical to the ones that code wrote. (covers `B1.13`, `BTS-1.6`)
- **AC-11** The strategy context shall offer exactly these members: the run's parameters, its instrument, its timeframes, the step time, the closed bars of a timeframe (AC-16), the open position, market buy, sell and close (AC-19), `dataset(<name>)` (`B1-reference-data` AC-49), the seeded random number generator (`B1-walking-skeleton` AC-32), `record` (AC-34) and `revise` (AC-36); none of them names or depends on the run kind (D-2). (covers `B1.13`, `BTS-1.6`) *Changed after this spec was done, by B1-execution AC-1, AC-2 (D-3), 2026-12-09: the context also offers limit and stop orders, `close` with a volume, `cancel`, `change`, `set_stops`, `orders`, `trades` and `signal`, and `position` holds the position's details.* *Changed after this spec was done, by B1-costs-margin AC-18 (D-10), 2026-12-09: the context also offers `account`.* *Changed after this spec was done, by B1-mz-e50-core D-10, 2026-12-10: the context also offers `server_time` and `daily_close`.* *Changed after this spec was done, by B1-shared-parts AC-15, AC-44 (D-2), 2026-12-11: the context also offers `size(entry, stop)` and `volume_rules`.* *Changed after this spec was done, by B1-independent-positions AC-4, AC-6, AC-9 (D-3), 2026-12-17: the context also offers `positions`, a `tag` on entry orders and a `position` argument to `close` and `set_stops`.*
- **AC-12** IF the strategy reads bars, the open position or a dataset, places an order, or records or revises an element during `setup`, THEN `bt run` shall exit 1 with `strategy <type> failed in setup: <error>` and write no run folder. (covers `B1.13`)
- **AC-13** IF the strategy raises an error in `on_step`, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8, the bar time being the step time. (covers `B1.13`)

### Several timeframes

- **AC-14** WHEN a run has several timeframes, `bt run` shall build each from the same cached M1 bars (`B1-market-data` AC-2) and make no bridge request a run of its lowest timeframe alone would not make. (covers `B1.15`, `ARCH-3.6`)
- **AC-15** The engine shall make one step for each distinct close time of the run's bars, in time order, and pass to `on_step` every bar that closes at that time, lowest timeframe first (D-3). A bar's close time is the start of its next period in broker server time, in UTC (D-13). (covers `B1.15`)
- **AC-16** WHEN `on_step` runs at step time `T`, the context shall return for each timeframe exactly the bars whose close time is at or before `T`, oldest first, and raise `IndexError` for any later bar. (covers `B1.15`, `ARCH-7.5`)
- **AC-17** IF a bar's close time is after the run's creation time (a bar still forming), THEN `bt run` shall neither give it to the strategy nor store it in `bars.parquet` (D-3). (covers `B1.15`, `ARCH-7.5`)
- **AC-18** WHEN the same config and seed run with the same `--from`, once with `--to` broker day `d` and once with a later `--to`, the `used` rows of `elements.parquet` with a step time up to the end of `d` shall be equal in both runs. (covers `B1.15`, `ARCH-7.5`)
- **AC-19** WHEN the strategy places a market order at step time `T`, the simulated broker shall fill it at the open of the first bar of the run's lowest timeframe whose open time is at or after `T`, at the prices of `B1-walking-skeleton` AC-24 (D-4). (covers `B1.15`) *Changed after this spec was done, by B1-execution AC-8, AC-10 (D-1), 2026-12-09: orders fill on the first M1 bar opening at or after `T`; for timeframes built from M1 the price is the same.*
- **AC-20** IF the run's lowest timeframe has no bar that opens at or after the step time of an order, THEN the simulated broker shall not fill it. (covers `B1.15`, `ARCH-7.5`)
- **AC-21** WHEN the run's last step is done with a position open, the engine shall close it at the close of the lowest timeframe's last bar, as `B1-walking-skeleton` AC-26 says. (covers `B1.15`)
- **AC-22** The as-of reads of a step shall use its step time as the known time (`B1-reference-data` AC-23). (covers `B1.15`, `ARCH-7.5`)
- **AC-23** The short-history check of `B1-market-data` AC-21 and AC-22 shall use the run's lowest timeframe. (covers `B1.15`, `BTS-1.16`)
- **AC-24** WHEN a run finishes, its `record.json` shall hold `timeframes`: one entry per timeframe, lowest first, with the timeframe, its bar count, the open time (UTC) of its first and last bar and the SHA-256 of its bars; `timeframe` and `bars` shall keep their `B1-walking-skeleton` AC-35 meaning for the lowest timeframe (D-12). (covers `B1.15`, `BTS-1.10`)
- **AC-25** WHEN a run finishes, `bars.parquet` shall hold every bar the strategy received, with a `timeframe` column, sorted by timeframe from lowest, then open time (D-12). (covers `B1.15`)
- **AC-26** WHEN a run with several timeframes finishes, `bt run` shall print all of them, lowest first and separated by spaces, where its summary prints the timeframe (`B1-walking-skeleton` AC-39). (covers `B1.15`)

### Parameter schema and export

- **AC-27** IF a registered strategy type has a parameter without a description, a category or a default, a number parameter without a minimum and a maximum, a choice parameter without its list of values, or a parameter that is neither a number, a boolean nor a choice, THEN `./check.sh` shall fail and name the type and the parameter (D-6). (covers `B1.17`, `BTS-1.38`)
- **AC-28** IF a registered strategy type's version is not an integer of at least 1, or two registered types share a type id, THEN `./check.sh` shall fail and name the type (D-8). (covers `B1.18`)
- **AC-29** WHEN `GET /api/v1/strategy-types` is requested, the API shall answer 200 with `{"types": [{"type", "version", "description", "config_schema"}]}`, sorted by type id, where `config_schema` is the JSON Schema (draft 2020-12) of the type's whole config of AC-1 (D-7). (covers `B1.17`, `B1.18`)
- **AC-30** The `config_schema` of a type shall give each parameter under `params` `description`, `default` and `x-category`, plus `minimum` and `maximum` for a number or `enum` for a choice. (covers `B1.17`, `BTS-1.38`)
- **AC-31** The `config_schema` of a type shall accept every config `bt run` accepts for that type, and refuse every config `bt run` refuses for an unknown or missing key, a value of the wrong type or a value out of its range. (covers `B1.17`)

### Chart elements

- **AC-32** IF a registered strategy type's chart elements for its default parameters hold an empty or duplicate name, a name over 40 characters **[P]** or with a control character, or a kind other than `line`, `level`, `zone` or `marker`, THEN `./check.sh` shall fail and name the type (D-9, D-10). (covers `B1.34`, `BTS-1.32`)
- **AC-46** IF the chart elements a strategy type declares for a run's parameters break a rule of AC-32, THEN `bt run` shall exit 1 with `strategy <type> failed in setup: <error>` and write no run folder. (covers `B1.34`)
- **AC-33** WHEN a run starts, `bt run` shall store the chart elements the type declares for the run's parameters in `record.json` as `chart_elements`, a list of `{"name", "kind"}` in declaration order (D-10). (covers `B1.34`, `BTS-1.32`)
- **AC-34** The strategy context shall offer `record(name, value)`, which stores the value the strategy used at the current step for a declared element: a number for `line` and `level`, a low and a high price for `zone`, and a price with an optional text for `marker` (D-9, D-11). (covers `B1.34`, `B1.35`, `BTS-1.32`, `BTS-1.33`)
- **AC-35** IF the strategy records an undeclared name, a value of the wrong shape for the element's kind, a number that is not finite, a zone whose low is above its high, a marker text over 40 characters **[P]** or with a control character, or the same name twice in one step, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.34`, `BTS-1.32`)
- **AC-36** The strategy context shall offer `revise(name, time, value)`, which sets the final value of a declared element at an earlier or the current step time to `value`, or to no value when `value` is `None`; the last revision of a step counts (D-11). (covers `B1.35`, `BTS-1.33`)
- **AC-37** IF the strategy revises an undeclared name, a time that is after the current step or is not a step time of the run, or a value other than `None` that AC-35 refuses for `record`, THEN `bt run` shall exit 1 with the text of `B1-walking-skeleton` AC-8 and write no run folder. (covers `B1.35`)
- **AC-38** WHEN a run finishes, `bt run` shall write `elements.parquet` with one `used` row per recorded value and one `final` row per step whose final value differs from its used value (a removed value and a value where none was used included), each with the name, the kind, the step time (UTC), the view (`used` or `final`) and the columns `value`, `low`, `high` and `text`, sorted by name, step time and view (D-11). (covers `B1.35`, `BTS-1.33`)
- **AC-39** WHEN `sample_ma_cross` runs, it shall declare `SMA <fast>` and `SMA <slow>` as `line` elements and record them as `B1-minimal-chart` AC-5 says. (covers `B1.34`)
- **AC-40** WHEN the same config, period and seed run twice on the same month and dataset versions, the two runs' `elements.parquet` and `bars.parquet` shall be byte-identical. (covers `B1.35`, `ARCH-7.4`)

### Chart endpoint

- **AC-41** WHEN `GET /api/v1/runs/{run_id}/chart` names a run stored by this spec, the API shall answer in the shape of `B1-minimal-chart` AC-14 with the bars of the run's lowest timeframe and, as `elements`, the `used` values of its `line` and `level` elements, each at its step time minus the lowest timeframe's length **[P]**. (covers `B1.34`, `ARCH-5.4`) *Changed after this spec was done, by B2-run-viewer AC-9–AC-11 (D-1), 2026-12-11: the chart endpoint answers a range at a picked timeframe and every element kind with its used and final values.*
- **AC-42** WHEN `GET /api/v1/runs/{run_id}/chart` names a run stored before this spec, the API shall answer as `B1-minimal-chart` AC-14 says. (covers `ARCH-5.4`)
- **AC-43** WHILE the bridge or the terminal is down, `GET /api/v1/strategy-types` shall answer as it does when it is up. (covers `B1.17`, `ARCH-3.6`)

### Deploy

- **AC-44** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2025-01-01 --to 2025-12-31` shall exit 0 and its link shall show the lines `SMA 10` and `SMA 30`, and `GET /api/v1/strategy-types` through the SSH tunnel shall list `sample_ma_cross` with version 1. (covers `B1.13`, `B1.17`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A higher timeframe closes when the lowest has no bar closing (XAUUSD with H1 and D1: the D1 bar closes at 00:00 server inside the 23:00–01:00 break) → a step with only the D1 bar in `closed` (AC-15); element values of that step are keyed by its own step time (D-11).
- 6.2 Timeframes listed out of order (`["D1", "H4"]`) → accepted; steps, `record.json` and `bars.parquet` order them lowest first.
- 6.3 A run reaching today → the forming bar of every timeframe is dropped (AC-17); today's D1 bar never reaches the strategy.
- 6.4 `period` in the config and only `--from` on the command line → `--from` from the command line, `to` from the config (AC-5); `from` after `to` gives the text of `B1-walking-skeleton` AC-6.
- 6.5 A declared element never recorded → listed in `chart_elements`, no rows in `elements.parquet`.
- 6.6 A revision equal to the used value → no `final` row (AC-38).
- 6.7 A revision of a step before the run's first step → not a step time of the run, so the run fails (AC-37).
- 6.8 A strategy type removed or renamed → its configs fail with `unknown strategy type: <type>` (`B1-walking-skeleton` AC-4); its stored runs still open.
- 6.9 A config with old flat keys (`symbol`, `timeframe`) → refused by AC-2, naming the first unknown key.
- 6.10 A run of M1 with D1 over several years → the M1 bars reach the strategy and `bars.parquet` as an M1 run's do today; memory follows `B1-walking-skeleton` 3.12 until `B1-execution` measures run time (`backtester/main-spec` 4.5.6).
- 6.11 An order at a step where the lowest timeframe's next bar comes after a weekend → filled at Monday's first bar open (AC-19).
- 6.12 Runs stored before this spec → their `record.json` has no `timeframes` or `chart_elements` and their `elements.parquet` the old columns; they open as before (AC-42).
- 6.13 A broker day with a DST change (Europe/Athens, last Sunday of March and of October) and bars on it → its D1 bar closes at the next server 00:00, after 23 or 25 hours, and the H4 or H1 period holding the change closes at its next period start (AC-15, D-13); no bar reaches the strategy before its last M1 bar has closed. MetaQuotes-Demo has no Sunday bars, so this shows only in synthetic data or with another broker.
- 6.14 A config with `"fast": 10.5` or `"spread_points": 2.5` → still refused as the wrong type (AC-2); only a zero fraction is accepted (AC-45).

## 7. Non-functional requirements

- 7.1 Load on the terminal: none added. Several timeframes are built from the M1 months one timeframe already needs (AC-14); `GET /api/v1/strategy-types` reads only code (AC-43).
- 7.2 Security: the strategy types endpoint is read-only and takes no input; configs are validated before any bridge request (AC-2–AC-6).
- 7.3 Determinism: steps, bars and elements come in one fixed order (AC-15, AC-25, AC-38); reruns give byte-identical files (AC-10, AC-40).
- 7.4 Observability: every refusal names the config file and field, or the strategy type and step time (AC-2, AC-13, AC-35).

## 8. Inputs (provenance)

- 8.1 Strategy configs, written by the admin — [deterministic: `strategies/<type>/<name>.json` in the image]
- 8.2 Strategy types, their parameter schemas, versions and chart elements — [deterministic: the type registry in code]
- 8.3 M1 bars and the bars built from them — [reused: `B1-market-data` AC-1, AC-2, AC-6]
- 8.4 Reference datasets and as-of reads — [reused: `B1-reference-data` AC-21–AC-29]
- 8.5 MT5 bars and specs — [external: MT5 terminal through the bridge, no request beyond a single-timeframe run of the same period (AC-14)]
- 8.6 Run folders and the chart endpoint — [reused: `B1-walking-skeleton` AC-34, `B1-minimal-chart` AC-1–AC-17]
- 8.7 The run's creation time, for dropping forming bars — [deterministic: the container clock, read in `entrypoints` (`B1-walking-skeleton` 8.9)]

## 9. Untrusted inputs

- 9.1 Strategy configs and `bt run` arguments → validated against the strict config format, the type's parameter schema and its timeframe rule before any bridge request (AC-2–AC-6); data, never instructions: never run, followed or shown unescaped.
- 9.2 Element names and marker texts → written by strategy code, not by users, but checked for length and control characters (AC-32, AC-35) and rendered as text by the UI (`B1-minimal-chart` 9.3); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** Multi-symbol runs move from B1.15 to a new stage item B5.8; a config's `instruments` is a list that holds exactly one symbol until then (founder, 2026-12-08). Why: no known strategy needs it (`margin_zone_e50` trades one instrument per run), and it would reshape the run record, trades, quality summary, metrics in points, spreads and the run viewer; the list keeps configs and strategy code unchanged when it comes. Rejected: building it now — large, with no user.
- **D-2** A strategy type implements `setup(ctx)` and `on_step(ctx, closed)` only, and its context is its only window on the run, with nothing that tells the run kind (founder, 2026-12-08). Placing orders is the signal → order step of B1.13: a signal run's broker turns orders into signals (`backtester/main-spec` D-5). This settles the shape of `backtester/main-spec` 4.5. Why: one class for every mode (ARCH-4.4), and no second decision path that can drift. Rejected: a separate `signal()` method that returns signals for the engine to turn into orders — two paths per strategy.
- **D-3** A step is a distinct close time of the run's bars; all bars closing then come in one `on_step` call, lowest timeframe first, and a bar is never given before its close time or while it is still forming (founder, 2026-12-08). Why: `margin_zone_e50` handles the H4 and daily close at 00:00 in its own order (source §8), and a bar is known only once complete (`backtester/main-spec` 3.1.3). Rejected: one call per bar — the strategy would act on the H4 bar before it sees the daily close of the same moment; including forming bars — a run to today would trade on an unfinished bar.
- **D-4** A market order placed at step `T` fills at the open of the first bar of the lowest timeframe that opens at or after `T` (founder, 2026-12-08). Single-timeframe runs keep their fills (AC-10). `B1-execution` moves fills to M1 (`backtester/main-spec` 4.5.3). Why: the first price after the decision the run has, without new data. Rejected: the next bar of the timeframe that closed — an H4 order after a D1 close would wait for the next D1 bar. *Replaced by B1-execution D-1, 2026-12-09.*
- **D-5** The config format of AC-1 replaces the flat format of `B1-walking-skeleton` AC-2: `instruments`, `timeframes`, `risk`, `costs`, optional `period` (each bound overridden by `--from` and `--to`), `datasets`, `params`; old keys are refused, and `sessions` comes with the session filter (founder, 2026-12-08). Why: B1.16 lists these groups, and grouped keys leave room for sizing modes and costs without new top-level keys. Rejected: accepting the old format too — two formats to keep valid for one committed config.
  - *Replaced in part by B1-shared-parts D-4, 2026-12-11: the session filter is the parameter `session`, not a top-level `sessions` key.*
- **D-6** Every parameter has a description, a free-text category chosen by its type (`Entry`, `Exit`, `Risk`), a default and an allowed range (minimum and maximum, or a list of values); parameters are numbers, booleans or choices, never free text; `./check.sh` refuses a type that breaks this (founder, 2026-12-08). Why: the launcher groups and prefills parameters (BTS-1.38), the assistant may change only within ranges (B4.3), and free text from a chat would be an untrusted input inside a strategy. Rejected: a fixed set of categories — types differ, and the founder can align labels by hand.
- **D-7** The schema is exported by `GET /api/v1/strategy-types`, one JSON Schema per type for its whole config, with categories as `x-category`; `B4-api` adds tiers and configs to the same resource (founder, 2026-12-08). Why: the API is what the UI and MCP read (ARCH-4.7), and one schema for the whole config lets the launcher and MCP validate a full request. Rejected: a `bt` command — no consumer reads the CLI; a separate endpoint per type — one more call for the list every client needs.
  - *Replaced in part by B4-api D-7, 2026-12-13: tiers and configs stay on `GET /api/v1/strategies`; `strategy-types` keeps only the schemas.*
- **D-8** A type's version is an integer from 1; `B1-execution`'s golden test pins each type's expected result to its version, so a changed result with the same version fails `./check.sh` (founder, 2026-12-08). Why: a logic change, a shared indicator change included, shows as a changed result. Rejected: a hash of the type's source file — fires on comment edits and misses changes in shared indicators.
- **D-9** Chart elements have four kinds: `line` (an indicator, joined point to point), `level` (a horizontal price, drawn flat), `zone` (a price band) and `marker` (a point at a price with an optional short text such as `True` or `False`). Pending orders, entries and exits are not declared; the viewer draws them from the run's order and trade records (founder, 2026-12-08). Why: covers what BTS-1.32 lists and `margin_zone_e50` draws (zones, E50 and edge levels, rollover markers, the ZigZag). Rejected: a pending-order kind — the same order would be stored twice, by the strategy and by the broker.
- **D-10** A type declares its elements from its parameters, so names can carry them (`SMA 10`); the run stores the declared list in `record.json`, and recording an undeclared name fails the run (founder, 2026-12-08). Why: the legend (B2.6) needs the list before any value is drawn, and the names already depend on parameters (`B1-minimal-chart` AC-5). Rejected: a fixed list per type — names could not show parameter values.
- **D-11** Element values are keyed by step time; `record` stores the value used at the current step, `revise` sets the final value of the current or an earlier step, and a final value is stored only where it differs from the used one (founder, 2026-12-08). This replaces `B1-minimal-chart` D-2. Why: BTS-1.33 shows what the strategy used next to what the value turned out to be, such as a ZigZag candidate later replaced; a bar's open time is ambiguous when timeframes close at different moments (6.1). Rejected: keying by the bar's open time — two steps can fall on one bar of the lowest timeframe; indicators storing final values on their own — the strategy decides which values it used.
- **D-12** **[P]** `record.json` keeps `timeframe` and `bars` for the lowest timeframe and adds `timeframes` (AC-24); `bars.parquet` gains a `timeframe` column (AC-25). Why: the run viewer and API read the lowest timeframe as before, and `B1-run-store` settles the final record (B1.27). Rejected: replacing `timeframe` and `bars` — the UI header and old runs would need changes now.
- **D-13** A bar's close time is the start of its next period in broker server time, converted to UTC; it equals the open time plus the timeframe's length except across a DST change (founder, 2026-12-08). Why: on a 25-hour broker day the open plus 24 hours comes an hour before the D1 bar's last M1 bar, so the strategy would see prices from after the step time (ARCH-7.5); the bar builder already counts periods in server time (`B1-market-data` D-2). Rejected: the open time plus the length — wrong on DST-change days.
- **D-14** A whole number with a zero fraction (`10.0`) counts as an integer in a config, as JSON Schema counts it (founder, 2026-12-08). Why: the exported schema (AC-29) then accepts and refuses exactly what `bt run` does (AC-31), so the launcher and MCP never pass a config `bt run` refuses. Rejected: refusing `10.0` in `bt run` — JSON Schema cannot refuse it, so AC-31 would need an exception.

## 11. Open questions

_None._
