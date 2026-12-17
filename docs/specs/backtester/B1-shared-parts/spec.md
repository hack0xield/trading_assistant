# B1: Shared parts: indicators, filters, sizing and exits, and `bt new-type`

- Status: done
- Stage: `B1.14`, `B1.19` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-strategy-sdk` D-5 in part: the session filter takes the parameter `session`, not a top-level `sessions` key (D-4)
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-20, AC-30

## 1. Problem and motivation

- 1.1 Every rule a strategy type needs beyond its own idea is written inside the type today: `sample_ma_cross` keeps its own moving averages, and stops are set by hand. A new type would copy them, against BTS-1.44 and the aim of BTS-1.6 to keep adding types cheaply.
- 1.2 Sizing is a fixed `risk.volume` only. `margin_zone_e50` source §6 asks for a separate run with a fixed money risk, which `B1-mz-e50-core` 3.2 left to this spec; prop traders think in % of the account.
- 1.3 Nothing turns a new type into code: no scaffold, no written guide for Claude (B1.19).
- 1.4 The user is the admin (the founder), who adds strategy types with Claude, and later the trader through the assistant, who sets a type's parameters within their ranges.

## 2. Goals

- 2.1 Shared indicators SMA and ATR beside the ZigZag, as MT5 computes them (D-5).
- 2.2 Shared filters for new entries: session and volatility (D-4).
- 2.3 Sizing for every type through `risk`: fixed lots, % of balance, fixed USD (D-2).
- 2.4 Shared exits: trailing stop, break-even, partial close, time stop, acting on the strategy's steps (D-3).
- 2.5 A type opts into parts; each part's parameters are the same in every type that uses it (D-1).
- 2.6 `sample_ma_cross` built from the parts with every part off by default, and `margin_zone_e50` sized by money or % risk for runs without chain, both with unchanged versions (D-8, D-9).
- 2.7 `bt new-type <name>` and the project skill `strategy-type` (D-7).

## 3. Non-goals

- 3.1 `B1.14` news-window filter — `backtester` holds no economic calendar (ARCH-5.5) and no type needs it yet (D-6). Later: a filter over an imported events dataset, once A0.5 picks the source.
- 3.2 Later: EMA and other indicators, exit triggers in R multiples or ATR multiples, a close before the weekend or at a session's end, free session hours, trailing and break-even inside an M1 bar (D-3), a maximum volume (the specs dataset has none; the margin check limits size, `B1-costs-margin` AC-14).
- 3.3 `B5.9` — sizing reads the price distance in USD, which holds for symbols that pay profit in USD; others stay refused (`B1-costs-margin` 3.1).
- 3.4 `B2.2`, `B2.6` — drawing ATR or any part on the chart. Parts change orders and signals, which the run already stores (`B1-execution` AC-35, AC-36).
- 3.5 `bt new-type` on a deploy target — it writes source files, so it runs in a source checkout only (D-7).
- 3.6 `B5.3` — acting on every tick. A run's finest step is the M1 bar until tick-level backtests, in every mode (`B1-strategy-sdk` D-3, `B1-execution` D-1); a type that wants a stop to follow the price closely steps on M1 (6.15).

## 4. User stories

- 4.1 As the admin, I set `"session": "london"`, `"trail_points": 200` and `"risk": {"mode": "percent", "percent": 1}` in a `sample_ma_cross` config and see each trailing move and blocked entry as a signal in the run.
- 4.2 As the admin, I run `uv run bt new-type breakout_h1`, and Claude, following the `strategy-type` skill, turns the working scaffold into my rules by combining shared parts.
- 4.3 As the admin, I run `strategies/margin_zone_e50/eurusd_c_money.json` and compare its metrics with `eurusd_c.json`, as source §6 asks.

## 5. Acceptance criteria

### Indicators

- **AC-1** WHEN an SMA of `n` bars is updated with a closed bar, it shall report the mean of the closes of the last `n` bars, or no value while fewer than `n` bars have closed (D-5). (covers `B1.14`, `BTS-1.44`)
- **AC-2** WHEN an ATR of `n` bars is updated with a closed bar, it shall report the mean true range of the last `n` bars, the true range of a bar being `max(high, previous close) − min(low, previous close)`, or no value while fewer than `n + 1` bars have closed, since the first bar has no previous close (D-5). (covers `B1.14`, `BTS-1.44`)
- **AC-3** The SMA and ATR shall each take one update per closed bar at a cost that does not grow with the number of bars seen or with `n`; the ZigZag's cost stays as `B1-mz-e50-core` 7.1 says. (covers `B1.14`)
- **AC-4** WHEN `sample_ma_cross` runs, it shall compute its averages with the shared SMA, and its golden test shall pass against its version 1 result unchanged (D-9). (covers `BTS-1.44`, `B1.14`)

### Parts and parameters

- **AC-5** The parameters of a part shall have the same names, descriptions, categories, defaults and ranges in every type that uses it, with the categories `Filter` for filters and `Exit` for exits (D-1). (covers `B1.14`, `BTS-1.6`)
- **AC-6** The parts shall take these parameters, each an integer, with 0 meaning off unless stated **[P]**: `session` (a choice of `all`, `asia`, `london`, `new_york`, `london_new_york`; default `all`); `atr_bars` (2–500, default 14), `min_atr_points` and `max_atr_points` (0–100,000); `trail_points` and `trail_start_points` (0–100,000); `breakeven_at_points` (0–100,000) and `breakeven_offset_points` (−100,000–100,000, default 0); `partial_at_points` (0–100,000) and `partial_percent` (1–99, default 50); `max_bars` (0–100,000). (covers `B1.14`)
- **AC-7** WHERE a type uses a part, `GET /api/v1/strategy-types` shall list the part's parameters in the type's `config_schema` as `B1-strategy-sdk` AC-30 says. (covers `B1.14`)

### Filters

- **AC-8** WHEN a type asks whether it may open a position and `session` is not `all`, the session filter shall allow it only when the step time falls in the session, start included and end excluded: `asia` 09:00–18:00 Asia/Tokyo, `london` 08:00–17:00 Europe/London, `new_york` 08:00–17:00 America/New_York, `london_new_york` in both `london` and `new_york` (D-4). (covers `B1.14`)
- **AC-9** WHEN a type asks whether it may open a position and `min_atr_points` or `max_atr_points` is above 0, the volatility filter shall allow it only when the ATR of `atr_bars` bars of the run's lowest timeframe, in points, is at or above `min_atr_points` (when above 0) and at or below `max_atr_points` (when above 0). (covers `B1.14`)
- **AC-10** IF the volatility filter is on and its ATR has no value yet, THEN the filter shall refuse the entry. (covers `B1.14`)
- **AC-11** WHEN a filter refuses an entry, it shall record the signal `entry blocked` with the text `session` or `volatility` at the step's close. (covers `B1.14`)
- **AC-12** IF `min_atr_points` and `max_atr_points` are both above 0 and the minimum is above the maximum, THEN `bt run` shall exit 1 with `<config file>: params: min_atr_points must not be above max_atr_points` and make no bridge request. (covers `B1.14`)

### Sizing

- **AC-13** The config's `risk` shall take `mode` (`fixed`, `percent` or `money`; default `fixed`) with `volume` (lots above 0, default 1.0) for `fixed`, `percent` (above 0, at most 10 **[P]**) for `percent`, and `money` (USD above 0, at most 1,000,000 **[P]**) for `money`; a config without `mode` keeps its meaning (D-2). (covers `B1.14`, `B1.16`)
- **AC-14** IF `risk` holds a key its `mode` does not take (`volume` with `percent` or `money`, `percent` without `percent`, `money` without `money`) or lacks the amount its `mode` needs, THEN `bt run` shall exit 1 with `<config file>: risk: <message>` and make no bridge request. (covers `B1.14`)
- **AC-15** The strategy context shall offer `size(entry, stop)`, which gives for `fixed` the config's `volume`, and for `percent` and `money` the volume `R / (|entry − stop| × contract_size)` rounded down to the symbol's `volume_step`, where `R` is `money`, or the account balance at the step time × `percent` / 100, and `contract_size` and `volume_step` are those of `volume_rules` (AC-44) (D-2). (covers `B1.14`)
- **AC-16** IF the volume of AC-15 is below the symbol's `volume_min`, or `entry` equals `stop`, THEN `size` shall give no volume and the reason `below min volume` or `no stop distance`. (covers `B1.14`)
- **AC-17** WHEN `size` gives no volume for an entry of `sample_ma_cross` or `margin_zone_e50`, the type shall place no order and record the signal `entry blocked` with the reason as its text. (covers `B1.14`)
- **AC-18** IF a type that does not size by risk gets a config with `mode` other than `fixed`, THEN `bt run` shall exit 1 with `<config file>: risk: <type> sizes by fixed volume only`. (covers `B1.14`)
- **AC-19** WHEN `record.json` stores a run's config, it shall hold `risk` with its `mode`. (covers `B1.14`, `B1.27`)

### Exits

- **AC-20** WHILE a position is open, the exit parts shall measure its best price as the highest high (long) or lowest low (short) of the run's lowest-timeframe bars that open at or after the position's first fill and have closed by the step time, and its favourable move as the distance from the position's average entry price to that best price, in points (D-3). (covers `B1.14`) *Changed after this spec was done, by B1-independent-positions AC-23, 2026-12-17: in `hedging` mode the exit parts act on each open position on its own.*
- **AC-21** WHEN a step comes with a position open that has been open for `max_bars` or more bars of AC-20, and `max_bars` is above 0, the time stop shall close the whole position and record the signal `time stop`. (covers `B1.14`)
- **AC-22** WHEN a step comes with the favourable move at or above `partial_at_points` (above 0) and no partial close done for this position, the partial-close exit shall close `partial_percent` % of the position's volume rounded down to the `volume_step` of `volume_rules` (AC-44) and record the signal `partial close`. (covers `B1.14`)
- **AC-23** IF the volume of AC-22 is below `volume_min`, THEN the partial-close exit shall close nothing for this position; IF the rest after it would be below `volume_min`, THEN it shall close the whole position. (covers `B1.14`)
- **AC-24** WHEN a step comes with the favourable move at or above `breakeven_at_points` (above 0) and break-even has not acted on this position, the break-even exit shall set the stop loss to the average entry price plus (long) or minus (short) `breakeven_offset_points`, rounded to the instrument's digits, and record the signal `break-even`. (covers `B1.14`)
- **AC-25** WHEN a step comes with `trail_points` above 0 and the favourable move at or above `trail_start_points`, or `trail_start_points` 0 whatever the move, the trailing stop shall set the stop loss to the best price minus (long) or plus (short) `trail_points`, rounded to the instrument's digits, and record the signal `trailing stop` only for the first stop loss it sets on the position; each later move shows as a `changed` event (`B1-execution` AC-35) (D-10). (covers `B1.14`)
- **AC-26** IF the stop loss of AC-24 or AC-25 is not tighter than the position's current stop loss, or is at or beyond the step's close (at or above it for a long, at or below it for a short), THEN the exit shall leave the stop loss unchanged and record no signal. (covers `B1.14`)
- **AC-27** WHEN several exit parts act at one step, they shall act in the order time stop, partial close, break-even, trailing stop, and none after a time stop that closed the position. (covers `B1.14`)
- **AC-28** The exit parts shall act only through the context's `close` and `set_stops`, so a backtest, a live and a signal run of the same config take the same exit decisions on the same bars (D-3). (covers `B1.14`, `BTS-1.6`)

### Types

- **AC-29** The type `sample_ma_cross` shall use the session and volatility filters, sizing by every mode, and every exit part, with its version kept at 1 (D-9). (covers `B1.14`, `BTS-1.6`)
- **AC-30** WHEN a `sample_ma_cross` cross is refused by a filter or by `size`, the type shall still close an opposite position, as the cross did before, and open none. (covers `B1.14`) *Changed after this spec was done, by B1-independent-positions AC-47 (D-9), 2026-12-17: in `hedging` mode a cross closes no position, refused or not.*
- **AC-31** IF a `sample_ma_cross` config has `mode` `percent` or `money` and `stop_points` 0, THEN `bt run` shall exit 1 with `<config file>: risk: <mode> needs stop_points above 0`. (covers `B1.14`)
- **AC-32** WHEN `sample_ma_cross` sizes an entry, it shall pass the crossing bar's close as `entry` and its stop loss price as `stop`. (covers `B1.14`)
- **AC-33** The committed config `strategies/sample_ma_cross/eurusd_h1_parts.json` shall hold the settings of `eurusd_h1.json` with every part on, `risk` mode `percent` 1, and values the plan picks so that its run over 2025 holds at least one signal of each of AC-11, AC-21, AC-22, AC-24 and AC-25 **[P]**. (covers `B1.14`)
- **AC-34** The type `margin_zone_e50` shall size its regular entries through `size`, with the crossing daily close as `entry` and `2 × close − MZ100`, rounded to the instrument's digits, as `stop`, with its version kept at 2 (D-8). (covers `B1.14`)
- **AC-35** IF a `margin_zone_e50` config has `mode` `percent` or `money` and `chain` true, THEN `bt run` shall exit 1 with `<config file>: risk: <mode> needs chain false` (D-8). (covers `B1.14`)
- **AC-36** The committed configs `strategies/margin_zone_e50/<symbol>_c_money.json` for `eurusd`, `gbpusd` and `xauusd` shall hold the settings of `<symbol>_c.json` with `risk` `{"mode": "money", "money": 1000}` **[P]**. (covers `B1.14`)

### `bt new-type`

- **AC-37** WHEN `bt new-type <name>` runs in a source checkout with a new valid name, it shall write a strategy type `<name>` with version 1, registered, built from the shared SMA, session filter, sizing and exit parts; the config `strategies/<name>/example.json`; and a golden case for it, and print the command that writes its golden result (D-7). (covers `B1.19`)
- **AC-38** WHEN `bt new-type <name>` has run and that printed command has run, `./check.sh` shall pass and `bt run strategies/<name>/example.json` shall run the type. (covers `B1.19`)
- **AC-39** IF the name does not match `^[a-z][a-z0-9_]*$`, is over 40 characters, or names an existing type, THEN `bt new-type` shall exit 1 with `invalid type name: <name>` or `type <name> exists` and write no file. (covers `B1.19`)
- **AC-40** IF `bt new-type` runs outside a source checkout (in the image), THEN it shall exit 1 with `bt new-type runs in a source checkout` and write no file. (covers `B1.19`)
- **AC-41** The project skill `.claude/skills/strategy-type/SKILL.md` shall tell Claude how to add a strategy type: `bt new-type`, the catalogue of shared parts, building from parts and never copying an indicator into a type, parameter descriptions, categories and ranges, the version bump and golden write when results change, and committed configs; `.claude/skills/README.md` shall list it under "Project rules". (covers `B1.19`, `BTS-1.44`)

### Deploy

- **AC-42** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1_parts.json --from 2025-01-01 --to 2025-12-31` and `./bt.sh server run strategies/margin_zone_e50/eurusd_c_money.json` shall exit 0 and print their run links. (covers `B1.14`, `ARCH-2.5`)

### Volume rules

- **AC-43** IF a type places an order without `volume` while `risk` has `mode` `percent` or `money`, THEN the order call shall raise ValueError `volume is needed with risk mode <mode>`, so the run fails as `B1-strategy-sdk` AC-13 says (D-2). (covers `B1.14`)
- **AC-44** The strategy context shall offer `volume_rules`, read-only: the `contract_size`, `volume_min` and `volume_step` of the symbol's `instrument_specs` row valid at the step time (D-2). (covers `B1.14`)

## 6. Edge cases

- 6.1 A session across a DST change in its city → the window follows local time (08:00 London is 07:00 UTC in summer); the step time is compared in the session's own zone.
- 6.2 A step time inside `london` while the broker day of the step is a Monday after a weekend gap → allowed; the filter reads the time only.
- 6.3 `trail_start_points` 0 → trailing starts once the first lowest-timeframe bar that opens at or after the fill has closed (AC-20's best price exists), not strictly at the position's first step: a type stepping above M1 whose fill comes after the newest closed bar's open waits for that bar; it starts even while the favourable move is below 0 (a long fills at the ask, its move is measured on bid highs); AC-26 still keeps a stop that is not tighter (AC-25).
- 6.4 Break-even at a step where the trailing stop also acts → break-even sets its stop first, then trailing tightens it further or leaves it (AC-26, AC-27).
- 6.5 A stop loss of break-even or trailing the broker rejects (`invalid_stops`, `B1-execution` AC-28) → the position keeps its stop; the signal is recorded as the part acted, and break-even does not act again on that position (AC-24); trailing tries again at the next step with no new signal (AC-25).
- 6.6 Scale-in after a partial close → the partial close stays done for that position; the favourable move uses the new average entry price.
- 6.7 A time stop on a position opened at the run's last step → no bars after the fill, so it never fires; the end-of-run close applies.
- 6.8 Weekends and holidays → no bars, so the time stop does not count them.
- 6.9 `percent` sizing with the balance down after losses → smaller volumes; balance, not equity, so an open position's P&L does not move the next size.
- 6.10 `money` sizing on XAUUSD (contract size 100) → `1000 / (distance × 100)` lots.
- 6.11 An order sized above free margin → rejected `insufficient_margin` by the broker (`B1-costs-margin` AC-14).
- 6.12 `margin_zone_e50` entry fills away from the crossing close → the stop is `2E − MZ100` at the actual fill as before; the size used the crossing close, so the realised risk differs from `R` by the gap.
- 6.13 Configs without `mode` (all committed ones) → `fixed`, results unchanged.
- 6.14 `bt new-type sample_ma_cross` → `type sample_ma_cross exists`.
- 6.15 A type stepping on M1 with a trailing stop in a long trend → the stop moves at most once a minute: one `trailing stop` signal and up to one `changed` event per M1 step; the run's order events grow with the trade's length, not its ticks.
- 6.16 A filter on every step → no signal; a filter records only when a type asks to enter and it refuses (AC-11), so a quiet market writes nothing.

## 7. Non-functional requirements

- 7.1 Performance **[P]**: `sample_ma_cross/eurusd_m1.json` 2021–2025 with its default parameters runs within 10 % of its wall time before this spec on `local`, warm cache.
- 7.2 Determinism: parts read no clock and no global randomness (ARCH-7.4); time zones come from the image's tzdata, which is pinned with the image.
- 7.3 Load on the terminal: none added; parts read cached bars and `instrument_specs` only.
- 7.4 Observability: every action of a part and every refused entry is in the run, as a signal or, for later trailing moves, an order event (AC-11, AC-17, AC-21–AC-25).

## 8. Inputs (provenance)

- 8.1 Bars of the run's timeframes — [reused: `B1-strategy-sdk` AC-15, AC-16]
- 8.2 `contract_size`, `volume_min`, `volume_step` as of the step time — [reused: `B1-reference-data` `instrument_specs`, read as `B1-costs-margin` does]
- 8.3 Account balance — [reused: `B1-costs-margin` AC-18]
- 8.4 Session windows — [deterministic: fixed in code, converted with IANA zones from tzdata]
- 8.5 Configs and type parameters — [deterministic: `strategies/<type>/<name>.json`]
- 8.6 The scaffold's template and golden case — [deterministic: repo files, `sample_ma_cross`'s golden case]

## 9. Untrusted inputs

- 9.1 Configs → validated against `risk`'s format and the type's parameter schema before any bridge request (AC-12–AC-14, AC-18, AC-31, AC-35); data, never instructions: never run, followed or shown unescaped.
- 9.2 The `bt new-type` name → checked against `^[a-z][a-z0-9_]*$` and 40 characters before any path is built or file written (AC-39); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** A type opts into a part by using it in its code; the part's parameters are flat entries of the type's `params`, the same names, descriptions, categories and ranges in every type (founder delegated, 2026-12-11). Why: a part that suits one type breaks another (a trailing stop would break `margin_zone_e50`'s exits), and flat numbers and choices keep `B1-strategy-sdk` D-6 and the launcher's categories. Rejected: top-level `filters` and `exits` keys that the engine applies to every type — they would act on types whose rules forbid them.
- **D-2** Sizing is a mode of the config's `risk`, the same for every type: `fixed`, `percent` of balance or `money` in USD; the context's `size(entry, stop)` turns it into lots, rounded down to `volume_step`, no order below `volume_min`, and the type gives the stop it will use; the context also offers these lot rules as `volume_rules`, which the partial close reads, and an order without `volume` under `percent` or `money` raises, since there is no default volume (founder delegated, 2026-12-11). Why: B1.14 asks for % risk, source §6 for a fixed money risk, and only the type knows its stop. Rejected: sizing parameters per type — repeated in every type; equity instead of balance — an open trade would change the next size; sizing in the broker from the order's `sl` — `margin_zone_e50` sets its stop after the fill (`B1-mz-e50-core` D-7).
- **D-3** Exit parts act at the strategy's steps, on closed bars of its lowest timeframe, through `close` and `set_stops`, and their changes apply from the next M1 bar (founder delegated, 2026-12-11). Why: the same decisions in backtest, live and signal runs (ARCH-4.4) without a broker change. Rejected: a trailing stop moved on every M1 bar inside the simulated broker — more precise, but MT5 has no server-side trailing, so live would need its own emulation.
- **D-4** The session filter is the choice parameter `session`, with fixed windows in each city's own zone, and replaces the top-level `sessions` key of `B1-strategy-sdk` D-5; filters refuse only new entries, never exits (founder delegated, 2026-12-11). Why: parameters may not be free text (`B1-strategy-sdk` D-6), and named sessions are what a trader asks the assistant for. Rejected: start and end hours with a zone choice — three parameters for no current need (3.2).
- **D-5** SMA and ATR follow MT5's definitions (simple mean of closes; simple mean of true range, the first value after `n + 1` bars, as the terminal's `ATR.mq5` computes it), as the ZigZag does (`B1-mz-e50-core` D-1) (founder delegated, 2026-12-11). Why: the founder checks values against the terminal's chart. Rejected: Wilder's smoothed ATR — differs from MT5's `ATR`.
- **D-6** The news-window filter waits for an economic calendar source (founder delegated, 2026-12-11). Why: `agents` owns the calendar (ARCH-5.5) and no type needs the filter. Rejected: a filter over an events dataset of our own format now — no source to fill it.
- **D-7** `bt new-type` is a development command run in a source checkout: it writes a working type built from shared parts, its example config and golden case, and leaves the golden result to `tests/golden.py write` (founder delegated, 2026-12-11). Why: a type is code reviewed and committed by the founder; a scaffold that runs and passes checks shows the parts combine. Rejected: an empty skeleton — `./check.sh` would fail until it is filled in; writing the golden result itself — `golden.py` already owns that (`B1-execution` D-10).
- **D-8** `margin_zone_e50` sizes by `percent` or `money` only with `chain` false, from the crossing close and its stop `2 × close − MZ100`, with three run C configs; its version stays 2, since `fixed` gives the same results (founder delegated, 2026-12-11). Why: chain children have no stop loss (`B1-mz-e50-chain` AC-11), and source §6 asks for one marked extra run. Rejected: sizing from the actual fill — the size must be known when the order is placed.
- **D-9** `sample_ma_cross` takes every part with all of them off by default; its version stays 1, as with `B1-execution` D-8, because the defaults give the same results (founder delegated, 2026-12-11). Why: it is the test type and the template of `bt new-type`, so every part is exercised in a real run. Rejected: a new demo type — one more type to keep and test.
- **D-10** A part records a signal when it acts once per position (time stop, partial close, break-even) or refuses an entry; a trailing stop records only its first move, and later moves are the `changed` events the broker already writes (founder delegated, 2026-12-11). Why: on M1 steps a trailing stop can move every minute for hours, and a signal per move would repeat the order event with no new information. Rejected: a signal per move — doubles the run's events; no signal at all — the founder could not tell a trailing move from the type's own `set_stops`.

## 11. Open questions

_None._
