# B1: Costs and margin: spread, commission, slippage, swaps, margin check

- Status: done
- Stage: `B1.21`, `B1.22` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-execution` D-10 in part: golden results are kept per type version and engine version (D-9)
- Changed later: B1-run-store (2026-12-10, after this spec was done): AC-3
- Changed later: B1-independent-positions (2026-12-17, after this spec was done): AC-15

## 1. Problem and motivation

- 1.1 A run pays only a fixed spread from the config (`B1-execution` AC-10, 3.1). It pays no commission, slippage or swaps, and it fills any volume whatever the account holds, so its results are better than a prop account would get.
- 1.2 Cached M1 bars carry their own spread, but it is often 0: on the server, every XAUUSD M1 bar of 2005-01 and 2010-01 and 65 % of EURUSD's in 2023-01 have spread 0; EURUSD 2005-01 shows a flat 30 points (measured 2026-12-09). A spread taken from the bars needs a floor.
- 1.3 `instrument_specs` holds the swaps, the triple-swap day, the margin mode and currency of each symbol (`B1-reference-data` AC-32); leverage was left to this spec (`B1-reference-data` 3.13), and MT5 has no commission property (`docs/guides/data-sources.md` 6.3).
- 1.4 The user is the admin (the founder), who judges a strategy by its net result on a prop-sized account; `B1-shared-parts` sizes positions by % risk and needs the account's balance.

## 2. Goals

- 2.1 A spread fixed in the config or taken from each M1 bar with a floor; commission per lot; fixed slippage; swaps with the triple-swap day (D-1–D-4).
- 2.2 An account with a starting balance and leverage from the config, and a margin check on every entry fill (D-5, D-6).
- 2.3 Trades and metrics in USD net of costs, with commission and swap shown apart (D-8); the account visible to the strategy (D-10).
- 2.4 Golden results that follow engine changes without bumping unchanged strategy types (D-9).

## 3. Non-goals

- 3.1 `B5.9` — conversion of P&L to the account currency through a conversion pair, moved there from stage B1 (D-7). A symbol that pays profit in another currency stays refused (`B1-walking-skeleton` AC-15), and the account currency stays USD.
- 3.2 Stop-out and margin calls: nothing closes a position when equity falls below the used margin, and the balance may go below 0 (founder, 2026-12-09). Challenge loss limits belong to `B5.6`.
- 3.3 Swap modes other than 0 and 1, margin modes other than 0 and 4, a fixed margin per lot and MT5's margin rate multipliers — none of the profile's symbols uses them (1.3); they are refused (AC-12, AC-17).
- 3.4 Commission history or per-symbol commission tables — one number per config; each run has one symbol.
- 3.5 Random slippage, and slippage that depends on volume or volatility (D-3).
- 3.6 `B2.5`, `B2.8`, `B4.13` — showing commission, swap and margin rejections in the UI or the API; the API keeps its shape (AC-22).
- 3.9 `B4.16` — the launcher that shows every setting with its default before a run (BTS-1.38); this spec only exports the cost and account settings in the config schema (AC-30). `bt run` prints no settings before a run.
- 3.7 `B1.26` — metrics beyond the totals of AC-20, and whether a win counts by points or by net USD, belong to `B1-run-store`.
- 3.8 Later: a commission dataset, a margin level shown per bar, the spread used per fill in `orders.parquet`.

## 4. User stories

- 4.1 As the admin, I run a config with `"spread_points": "bar"`, `"min_spread_points": 2` and `"commission_per_lot": 3.5`, and see in the summary what commission and swaps cost the strategy over five years.
- 4.2 As the admin, I set `"account": {"balance": 10000, "leverage": 30}` and see in `orders.parquet` which entries the account could not afford (`insufficient_margin`).

## 5. Acceptance criteria

### Config

- **AC-1** The `bt run` config's `costs` object shall accept `spread_points` (an integer of at least 0, or `"bar"`) and the optional `min_spread_points` (an integer of at least 0, default 0), `commission_per_lot` (a finite number of at least 0, USD per lot per side, default 0) and `slippage_points` (an integer of at least 0, default 0) (D-1–D-3). (covers `B1.21`, `B1.16`)
- **AC-2** The `bt run` config shall accept an optional `account` object with `balance` (a finite number above 0, USD, default 100,000) and `leverage` (an integer from 1 to 1,000 **[P]**, default 100) (D-5). (covers `B1.22`, `B1.16`)
- **AC-30** The JSON Schema of each type's config (`B1-strategy-sdk` AC-29) shall give every `costs` and `account` field a description, its default and its allowed range, so the launcher of `B4.16` can show them like the strategy's parameters (D-11). (covers `B1.17`, `B1.21`, `B1.22`, `BTS-1.38`)
- **AC-3** IF a config sets `costs.min_spread_points` while `costs.spread_points` is an integer, THEN `bt run` shall exit 1 with `<config file>: costs.min_spread_points: applies only when spread_points is "bar"` and make no bridge request. (covers `B1.21`) *Changed after this spec was done, by B1-run-store AC-57 (D-11), 2026-12-10: only a floor above 0 is refused; a floor of 0 with an integer spread is accepted.*

### Spread

- **AC-4** WHERE `costs.spread_points` is `"bar"`, the simulated broker shall take the ask of each M1 bar's open, high, low and close as the bid plus the larger of that bar's spread and `costs.min_spread_points`, in points (D-1). (covers `B1.21`)
- **AC-5** WHERE `costs.spread_points` is `"bar"` and `costs.min_spread_points` is 0, IF any M1 bar of the run's period has spread 0, THEN `bt run` shall print `warning: <n> of <m> M1 bars have spread 0; set costs.min_spread_points` and go on. (covers `B1.21`)

### Commission and slippage

- **AC-6** WHEN an order, a stop loss, a take profit or an end-of-run close fills, the simulated broker shall charge the trade that fill belongs to a commission of `costs.commission_per_lot` × the filled volume, rounded to cents (D-2). (covers `B1.21`)
- **AC-7** WHEN a market order, a `close`, a stop entry or a stop loss fills, the simulated broker shall move the fill price of `B1-execution` AC-10, AC-12, AC-13 or AC-19 by `costs.slippage_points` points against the account (up for a buy, down for a sell), to no higher than the M1 bar's ask high for a buy and no lower than its bid low for a sell (D-3). (covers `B1.21`)
- **AC-8** The simulated broker shall fill limit orders, take profits and end-of-run closes with no slippage (D-3). (covers `B1.21`)

### Swaps

- **AC-9** WHEN a broker day from Monday to Friday ends (00:00 broker server time) while a position is open (its first fill is before that time and no fill before it closed it), the simulated broker shall charge the position `swap_long` for a long or `swap_short` for a short × point × contract size × the open volume, rounded to cents, from the `instrument_specs` row the as-of view returns at that time (D-4). (covers `B1.21`)
- **AC-10** WHEN the broker day that ends has the weekday `swap_rollover3days` (0 Sunday … 6 Saturday), the simulated broker shall charge three times the swap of AC-9 (D-4). (covers `B1.21`)
- **AC-11** WHERE that row's `swap_mode` is 0, the simulated broker shall charge no swap. (covers `B1.21`)
- **AC-12** IF an `instrument_specs` row of the run's symbol, in the version the run reads and valid at any time in the run's period, has a `swap_mode` other than 0 or 1, THEN `bt run` shall exit 1 with `<symbol>: swap mode <n> is not supported yet` before it requests any bars, and write no run folder. (covers `B1.21`)

### Margin

- **AC-13** WHEN an entry order, a scale-in included, would fill volume `v` at price `p`, the simulated broker shall compute the margin it needs from the `instrument_specs` row the as-of view returns at that time: `v × contract_size ÷ leverage` for `calc_mode` 0 and `v × contract_size × p ÷ leverage` for `calc_mode` 4, multiplied by `p` when the margin currency is the symbol's base currency, in USD (D-6). (covers `B1.22`)
- **AC-14** IF the margin of AC-13 is above the free margin of AC-15 at that time, THEN the simulated broker shall not fill the order and shall record it as rejected with reason `insufficient_margin` (D-6). (covers `B1.22`)
- **AC-15** The simulated broker shall take the free margin as equity minus used margin, where the balance is `account.balance` plus the `usd` of the run's closed trades, equity is the balance plus the open position's floating result (its price result at the last processed M1 close, on the bid for a long and the ask for a short, plus its swaps and commissions so far), and used margin is AC-13's margin of the open volume at the position's average entry price (D-6). (covers `B1.22`) *Changed after this spec was done, by B1-independent-positions AC-21 (D-1), 2026-12-17: in `hedging` mode equity counts every open position's floating result and used margin sums each position's margin at its own entry price.*
- **AC-16** The simulated broker shall never refuse a `close`, a stop loss, a take profit or an end-of-run close for margin. (covers `B1.22`)
- **AC-17** IF an `instrument_specs` row of the run's symbol, in the version the run reads and valid at any time in the run's period, has a `calc_mode` other than 0 or 4, a `margin_initial` above 0, or a margin currency that is neither USD nor, with `calc_mode` 0 and profit in USD, the symbol's base currency, THEN `bt run` shall exit 1 with `<symbol>: margin calc mode <n> is not supported yet`, `<symbol>: fixed margin per lot is not supported yet` or `<symbol>: margin in <currency> is not supported yet` before it requests any bars, and write no run folder. (covers `B1.22`)
- **AC-18** The strategy context shall offer `account`, with `balance`, `equity`, `margin` (used) and `free_margin` in USD as AC-15 defines them at the step time (D-10). (covers `B1.22`, `B1.13`)

### Records and output

- **AC-19** WHEN a run finishes, `trades.parquet` shall hold, besides the columns of `B1-execution` AC-39, `commission` (the trade's commissions, as 0 or a negative amount) and `swap` (its swaps), in USD, and `usd` shall be its price result plus `commission` plus `swap`, rounded to cents; `points` shall stay the price result only (D-8). (covers `B1.21`, `BTS-1.8`)
- **AC-20** WHEN a run finishes, `metrics.json` shall hold `starting_balance` equal to `account.balance`, and `commission_usd` and `swap_usd`, the sums of the trades' `commission` and `swap` rounded to cents. (covers `B1.21`, `B1.22`, `BTS-1.8`)
- **AC-21** WHEN a run finishes, `bt run` shall print, after the line of `B1-execution` AC-57, `costs: commission <x> USD, swap <y> USD` with the totals of AC-20. (covers `B1.21`)
- **AC-22** WHEN an API endpoint names a run stored before or after this spec, the API shall answer with the fields it answers with before this spec. (covers `ARCH-5.4`)
- **AC-23** WHEN a run finishes, its `record.json` shall hold `engine_version` `"3"` (D-9). (covers `B1.21`, `BTS-1.10`)

### Golden and property tests

- **AC-24** The golden test of `B1-execution` AC-45–AC-48 shall keep one expected result per strategy type version and engine version, and compare a golden run only with the expected result of the type's current version and the current engine version (D-9). (covers `B1.33`)
- **AC-25** IF no expected result exists for the type's current version and engine version, THEN `./check.sh` shall fail with `no golden result for <type> v<version> on engine <engine>; write it with <command>`; the command of `B1-execution` AC-48 shall refuse an existing pair with `<type> v<version> already has a golden result on engine <engine>; raise a version` (D-9). (covers `B1.33`)
- **AC-26** The property tests of `B1-execution` AC-51 shall also draw random cost settings (a fixed spread, or `"bar"` with random bar spreads, zeros included, and floor; commission; slippage; balance; leverage) and fail when any of AC-6, AC-7, AC-14, AC-19 or `B1-execution` AC-52–AC-55 does not hold. (covers `B1.33`, `B1.21`, `B1.22`)

### Configs and deploy

- **AC-27** The committed config `strategies/sample_ma_cross/eurusd_m1_bar_spread.json` shall hold the settings of `eurusd_m1.json` with `spread_points` `"bar"`, `min_spread_points` 2 and `commission_per_lot` 3.5 **[P]**. (covers `B1.21`)
- **AC-28** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_h1.json --from 2021-01-01 --to 2025-12-31` shall exit 0 and print a `costs:` line whose swap is not 0. (covers `B1.21`, `ARCH-2.5`)
- **AC-29** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/sample_ma_cross/eurusd_m1_bar_spread.json --from 2021-01-01 --to 2025-12-31` shall exit 0 and print a `costs:` line whose commission is below 0. (covers `B1.21`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A long held from Wednesday 23:00 to Thursday 01:00 broker time → one triple swap (AC-10); from Friday into Monday → one swap for Friday, none for Saturday or Sunday (AC-9).
- 6.2 A position opened and closed within one broker day → no swap.
- 6.3 A partial close before the day ends → the swap is charged on the volume still open (AC-9).
- 6.4 A day boundary on a holiday or inside a data gap → charged by weekday, as MT5 does (D-4).
- 6.5 A new `instrument_specs` row with other swaps during the run → each day's charge uses the row valid then (AC-9).
- 6.6 XAUUSD 2005–2010 with `"bar"` and no floor → every ask equals the bid; the warning of AC-5 names the count.
- 6.7 Slippage larger than the bar's range → the fill is capped at the bar's ask high or bid low (AC-7), so `B1-execution` AC-53 still holds.
- 6.8 A pending entry refused for margin → rejected and never retried; the other orders of its `oco` group stay pending.
- 6.9 A tiny balance or leverage 1 → every entry is rejected `insufficient_margin`; the run finishes with 0 trades.
- 6.10 Losses take the balance below 0 → the run goes on (3.2); every later entry is rejected for margin.
- 6.11 Commission on an end-of-run close → charged like any fill (AC-6).
- 6.12 An entry fill moved by slippage to or beyond its stop loss → rejected `invalid_stops` (`B1-execution` AC-27).
- 6.13 Runs stored before this spec → no `commission` or `swap` columns and no new metrics; the API answers as before (AC-22).
- 6.14 A config written before this spec → still valid: every new key has a default.

## 7. Non-functional requirements

- 7.1 Determinism: no randomness in costs (D-3); the same config, data, dataset versions and seed give byte-identical `trades.parquet` and `metrics.json` (`B1-reference-data` AC-30).
- 7.2 Load on the terminal: none added; costs read only cached M1 bars and stored `instrument_specs` versions.
- 7.3 Performance: swaps and margin are computed only while a position is open or an entry fills (`B1-execution` 7.4); `"bar"` adds one integer per M1 bar in memory.

## 8. Inputs (provenance)

- 8.1 M1 bars with their spread — [reused: `B1-market-data` AC-1, AC-2]
- 8.2 Swaps, triple-swap day, margin mode, margin currency, contract size — [reused: `B1-reference-data` AC-24, AC-32]
- 8.3 Cost and account settings — [deterministic: the run's config file]
- 8.4 Commissions, swaps, margins and net results — [deterministic: computed by the engine from the inputs above]
- 8.5 Golden cases and expected results — [reused: `B1-execution` AC-45]

## 9. Untrusted inputs

- 9.1 Config values → validated against the config schema before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.2 Currency names and modes in `instrument_specs`, which came from the broker → compared with known values and printed as one line with control characters removed (`B1-reference-data` 9.2); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** `costs.spread_points` is either a fixed number of points or `"bar"`: each M1 bar's own spread, never below `costs.min_spread_points` (founder, 2026-12-09). Why: B1.21 asks for both, and the cached bar spreads are often 0 (1.2), so a floor keeps them from being free. Rejected: the bar spread as is — whole years of XAUUSD would trade at no spread; a floor required in `"bar"` mode — the warning of AC-5 is enough to notice it.
- **D-2** Commission is `costs.commission_per_lot`, USD per lot per side, charged on every fill (founder, 2026-12-09). Why: MT5 gives no commission (guide 6.3); prop firms charge per lot, and per side splits a partial exit cleanly. Rejected: per round turn — a partial close would need half a charge; a dataset — no source and no known history.
- **D-3** Slippage is a fixed `costs.slippage_points`, against the account, on market orders, `close`, stop entries and stop losses, capped at the M1 bar's range (founder, 2026-12-09). Why: those orders fill at the market and can slip; limits and take profits fill at their price or better; the cap keeps every fill a price the bar traded. Rejected: random slippage from the seed — runs of two configs would differ by noise; slippage on limits — a limit never fills worse than its price.
- **D-4** Swaps follow MT5: one charge for each broker day from Monday to Friday that ends while a position is open, three at the end of the `swap_rollover3days` weekday, none for Saturday and Sunday; holidays count like weekdays; values come from the `instrument_specs` row valid at that time (founder, 2026-12-09). This replaces `backtester/main-spec` 3.1.5's "the trading calendar defines the triple-swap day". Why: the broker publishes the triple-swap day per symbol, and `trading_calendar` has no holiday rules for swaps. Rejected: swaps by the trading calendar's open days — would skip charges MT5 makes.
- **D-5** The account is USD; `account.balance` (default 100,000) and `account.leverage` (default 100) come from the config (founder, 2026-12-09). This settles `B1-reference-data` 3.13. Why: the margin check needs a balance and a leverage, and a backtest models the trader's prop account, not our demo account; each run has one symbol, so one leverage per run is per symbol. Rejected: leverage from the MT5 account — that is our demo's 1:100, and reading it would need the terminal (ARCH-3.6).
- **D-6** Margin is checked when an entry fills, scale-ins included, against free margin: equity (balance plus the open position's floating result at the last processed M1 close) minus the used margin at the position's average entry price; a refused entry is recorded `insufficient_margin`; closes are never refused; there is no stop-out (founder, 2026-12-09). Why: MT5 reserves no margin for pending orders and checks at execution; the last processed close is the latest price the engine has settled. Rejected: a check at placement — pending orders reserve nothing; used margin repriced every bar — work on every M1 bar for a value that changes little.
- **D-7** Conversion through a conversion pair moved from stage B1 to `B5.9` (founder, 2026-12-09). Symbols that pay profit in another currency stay refused, as `B1-walking-skeleton` D-5 says, and EUR or GBP margin is converted at the symbol's own price (AC-13). Why: EURUSD, GBPUSD and XAUUSD all pay profit in USD; crosses need a second symbol's bars, which multi-symbol runs (B5.8) bring. Rejected: converting USD-based pairs such as USDJPY now — no profile symbol needs it.
- **D-8** A trade's `usd` is its net result (price result, commission and swap); `points` is the price result only; `commission` and `swap` are their own columns (founder, 2026-12-09). Why: metrics and the balance then include costs with no change to how they are summed, and `B1-execution` AC-54 still holds. Rejected: `usd` gross with net computed in metrics — two balances to keep apart.
- **D-9** The engine version is raised whenever an engine change changes the result of an unchanged type and config; this spec raises it from 2 to 3. Golden expected results are kept per type version and engine version, and the write command never overwrites a pair (founder, 2026-12-09). This replaces `B1-execution` D-10 in that results were kept per type version only. Why: swaps change `sample_ma_cross`'s result while its logic stays the same, and `B1-strategy-sdk` D-8 raises a type version only when its logic changes. Rejected: bumping `sample_ma_cross` to v2 — breaks that rule, and every engine change would bump every type.
- **D-10** The strategy context offers `account` (balance, equity, used and free margin) at the step time (founder, 2026-12-09). Why: sizing by % risk (B1.14) needs the balance, and a strategy may stand aside when margin is short. Rejected: leaving it to `B1-shared-parts` — this spec defines the account, so its view belongs here.
- **D-11** Costs and account settings keep defaults (commission, slippage and floor 0; 100,000 USD at 1:100), and the web UI's launcher shows them before a run, as BTS-1.38 already asks for every setting; `bt run` does not (founder, 2026-12-09). Why: the founder starts runs from the web UI, where a default left at 0 is visible before the run; existing configs keep working. Rejected: requiring commission and slippage in every config — the launcher already shows them; printing them from `bt run` — not where the founder starts runs.

## 11. Open questions

_None._
