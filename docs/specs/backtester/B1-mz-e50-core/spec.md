# B1: Margin Zone E50 core: MT5 ZigZag, margin zones, E50 entry, exits, CME margins, runs A–C

- Status: done
- Stage: `B1.37` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B0-mt5-bridge` D-4 in part: the broker profile gains `daily_close` (D-2)
- Changed later: B1-mz-e50-chain (2026-12-11, after this spec was done): AC-18, AC-29, AC-40, D-8
- Changed later: fixes-2026-12-13 (2026-12-13, after this spec was done): AC-32

## 1. Problem and motivation

- 1.1 B1's "Done when" needs the founder's first strategy, `margin_zone_e50` (`docs/strategies/margin_zone_e50/README.md`), running on the server from a JSON config. Only the test type `sample_ma_cross` exists.
- 1.2 The type needs parts nothing provides yet: an H4 ZigZag as a shared indicator (BTS-1.44, B1.37), CME maintenance margins as a dataset (`docs/guides/data-sources.md` 4), a daily close at the broker's rollover (source `margin-zones.md` §5), and the entry and exit rules of source rev 1 (`source/eng/e50-near-tp-exit2c.md`).
- 1.3 The strategy README leaves open which futures contract counts, from when a margin value applies, and how a margin becomes a price distance for GBPUSD and XAUUSD (README 5.1, 5.2; `backtester/main-spec` 6.3).
- 1.4 The user is the admin (the founder), who checks the ZigZag against MT5 charts and compares runs A, B and C.

## 2. Goals

- 2.1 A shared ZigZag indicator: MetaTrader 5's own ZigZag, computed bar by bar without look-ahead. This is the definition the B1.37 spike asks for (D-1).
- 2.2 A `cme_margins` dataset, and a converter that turns CME's PDFs into a file `bt data import` reads (D-4, D-6).
- 2.3 The strategy type `margin_zone_e50` version 1, with margin zones, E50, the daily close at the broker's rollover, the two-close entry, take profit and the original stop, and the two-close early exit. Runs A–C of source §12 are parameters, with nine configs (D-8). This starts `B1.32`; `B1-mz-e50-chain` adds run D and owns `B1.32` (`backtester/main-spec` 1.2, 8.2.2).
- 2.4 A golden case and tests for the source's numeric examples (§10) and checks (§13).
- 2.5 Deployed: run C on EURUSD runs on the server, `bt rerun` reproduces it, and the founder has confirmed the ZigZag against the terminal's chart (D-1).

## 3. Non-goals

- 3.1 `B1.32` run D — the chain after a take profit and its limit retest (source rev 2 §14) belong to `B1-mz-e50-chain`, which owns `B1.32` for `check-spec.py --stage` (`backtester/main-spec` 8.2.2).
- 3.2 `B1.14`, `B1.19` — other shared filters, position sizing (including the fixed-money-risk run of source §6), other shared exits and `bt new-type` belong to `B1-shared-parts`. Runs here use the fixed `risk.volume`.
- 3.3 Symbols other than EURUSD, GBPUSD and XAUUSD, inversely quoted pairs (USDJPY against 6J) and other metals (README 5.2) are refused (AC-31). A new symbol needs its CME contract added in its own spec.
- 3.4 A futures contract calendar dataset — the front month is the one CME's file marks `-01` (D-4). The dates in guide 5 stay for reference.
- 3.5 Margin history before 2020-09-30 (guide 4.9) — a candidate with no margin value yet gets no zone (AC-14).
- 3.6 `B2.2` — drawing zones and True/False markers. The current viewer draws only lines, so ZigZag, E50, MZ0 and MZ100 are lines; the `Margin zone` and `Daily close` elements are recorded now and drawn by `B2-run-viewer`.
- 3.7 `B1.24` — a take-profit-first scenario and the `close_price_proxy` scenario (source §7, §8). One same-bar rule applies (`B1-execution` D-2).
- 3.8 `B5.5` — comparing runs A–C side by side. Each run has its own metrics.
- 3.9 Later: source §11's per-trade origin columns (origin levels, warning counts, MAE and MFE); §12's counts of skips by reason and results without end-of-data trades; a check on a held-out period; an automated comparison with the terminal's own ZigZag through an MQL5 export script (D-1).

## 4. User stories

- 4.1 As the admin, I convert the three CME PDFs on my machine and import the result on the server with one command, so that runs read the margin valid at each H4 close.
- 4.2 As the admin, I run `eurusd_a`, `eurusd_b` and `eurusd_c` over 2020-10-01 to 2026-09-30 and compare their metrics.
- 4.3 As the admin, I open run C's link next to the terminal's EURUSD H4 chart with ZigZag(12,5,3) and see the same pivots.

## 5. Acceptance criteria

### ZigZag

- **AC-1** WHEN an H4 bar closes, the ZigZag indicator shall hold the same points, prices and kinds (high or low) as a full recalculation of MT5's `Examples\ZigZag` algorithm with the same `depth`, `deviation` (in points) and `backstep` over the H4 bars closed so far (D-1). (covers `B1.37`)
- **AC-2** The ZigZag shall be a shared indicator outside the strategy type, which sets only its parameters. (covers `BTS-1.44`, `B1.37`)
- **AC-3** WHILE the run has fewer than 100 closed H4 bars, or the ZigZag has no point yet, the ZigZag shall report no candidate (D-1). (covers `B1.37`)
- **AC-4** The ZigZag's candidate shall be its newest point: a high while it searches for the next low, a low while it searches for the next high. A new candidate version shall start whenever the newest point's price or kind changes. (covers `B1.37`)
- **AC-5** WHEN a candidate version becomes known, the strategy shall record its price as the used value of the line `ZigZag` at that step. (covers `B1.35`, `BTS-1.33`)
- **AC-6** WHEN a later H4 bar moves or removes an earlier ZigZag point, the strategy shall revise the final `ZigZag` value at that point's step to its final price, or to no value. The final view then shows the points of AC-1 on the last bar. (covers `B1.35`, `BTS-1.33`)

### Daily close

- **AC-7** The broker profile format shall accept an optional `daily_close` `{zone, time}` (an IANA zone and `HH:MM`), and `brokers/metaquotes-demo.json` shall set it to `America/New_York`, `17:00` (D-2). (covers `ARCH-3.10`)
- **AC-8** The strategy shall take as the daily close of broker day D the close of the last M1 bar of D that opens before `T_roll(D)`. `T_roll(D)` is the instant of the profile's `daily_close` that falls in (D 00:00, D+1 00:00] server time. The close becomes known at the first step at or after `T_roll(D)`. (covers `ARCH-7.5`)
- **AC-9** IF `trading_calendar` does not mark day D `open`, D has no M1 bar before `T_roll(D)`, or that bar opens more than 120 min **[P]** before `T_roll(D)`, THEN the strategy shall treat D's daily close as invalid. (covers `ARCH-7.5`)
- **AC-10** The strategy shall treat two daily closes as consecutive only when both are valid and no broker day between their days has an M1 bar in the run (D-11). (covers `BTS-1.6`)
- **AC-11** WHEN a valid daily close becomes known, the strategy shall record the marker `Daily close` at its price, with the text `True` or `False` when it completes a crossing (AC-17) and no text otherwise. (covers `B1.34`, `BTS-1.32`)

### Margin zones

- **AC-12** The strategy shall compute `dFMZ = MM / contract unit` and `dIMZ = 1.1 × dFMZ`. The product and unit are EC and 125,000 for EURUSD, BP and 62,500 for GBPUSD, GC and 100 for XAUUSD. MM is the product's `cme_margins` value valid at the candidate version's known time (D-3, D-5). (covers `BTS-1.15`)
- **AC-13** WHEN a candidate version becomes known, the strategy shall create one zone version known at that step. From a high H it is short, with `MZ0 = H − dFMZ`, `MZ100 = H − dIMZ`, `MZ50 = (MZ0 + MZ100) / 2` and `E50 = (H + MZ50) / 2`, none of them rounded. From a low it is mirrored and long (source §3). (covers `BTS-1.6`)
- **AC-14** IF `cme_margins` has no value for the product valid at a candidate version's known time, THEN the strategy shall create no zone version for that candidate version. (covers `BTS-1.15`)
- **AC-15** The strategy shall create no zone version when only the margin changes (D-3). (covers `BTS-1.6`)
- **AC-16** WHEN an H4 bar closes while a zone version exists, the strategy shall record the lines `E50`, `MZ0` and `MZ100`, and the zone `Margin zone` from MZ100 to MZ0, of the newest zone version. (covers `B1.34`, `BTS-1.32`)

### Crossings and entry

- **AC-17** WHEN two consecutive valid daily closes, both known strictly after the newest zone version's known time, lie strictly on opposite sides of its E50, the strategy shall record the signal `true cross` at the second close's price when the move is toward the zone (down for a short zone, up for a long one), and `false cross` otherwise. (covers `BTS-1.6`)
- **AC-18** WHEN a `true cross` is recorded while no position is open and no entry is pending, and its zone version has made no trade, the strategy shall place a market order in the zone's direction at that step, with take profit MZ0 rounded to the instrument's digits and no stop loss (D-7). (covers `BTS-1.6`) *Changed after this spec was done, by B1-mz-e50-chain AC-18 (D-5), 2026-12-11: with `chain` true, a pending child zone does not block the entry; the entry supersedes it.*
- **AC-19** IF either close of a `true cross` became known at or before the last exit of a position filled, THEN the strategy shall place no entry. (covers `BTS-1.6`)
- **AC-20** IF an entry would fill at or beyond MZ0, THEN the run shall hold no position from it: the simulated broker rejects it with `invalid_stops` (`B1-execution` AC-27), in every variant (D-7). (covers `BTS-1.6`)
- **AC-21** WHEN an entry fills at price E, the strategy shall set, at the next step, a stop loss of `2E − MZ100` and a take profit of MZ0 (`take_profit: mz0`) or MZ100 (`take_profit: mz100`), both rounded to the instrument's digits. The stop loss does not depend on `take_profit` (source §13.2). (covers `BTS-1.6`)
- **AC-22** IF the simulated broker rejects the stops of AC-21, THEN the strategy shall close the position at market and record the signal `invalid trade geometry`. (covers `BTS-1.6`)
- **AC-23** WHILE a position is open, the strategy shall keep its stop loss, take profit and origin E50 as they were set at entry, whatever later candidate and zone versions say. (covers `BTS-1.6`)
- **AC-24** WHEN a daily close and an H4 close come in the same step, the strategy shall handle the early exit first, then the entry with the zone versions known before the step, then the ZigZag update (source §8). (covers `ARCH-7.5`)

### Early exit

- **AC-25** WHERE `early_exit` is true, WHEN a valid daily close known after the entry filled is adverse (below the origin E50 for a long, above it for a short) while the trade has no warning, the strategy shall mark a warning and record the signal `warning`. (covers `BTS-1.6`)
- **AC-26** WHERE `early_exit` is true, WHEN the daily close consecutive to a warning's close is adverse too, the strategy shall close the position at market at that step and record the signal `early exit`. The trade's exit reason is `signal`. (covers `BTS-1.6`)
- **AC-27** WHERE `early_exit` is true, WHEN the next daily close after a warning is equal to the origin E50, on the zone side, invalid or not consecutive, the strategy shall clear the warning and record the signal `warning reset`. That close may itself start a new warning (AC-25). (covers `BTS-1.6`)
- **AC-28** WHERE `early_exit` is false, the strategy shall close a position only through its stop loss, its take profit or the end of the run. (covers `BTS-1.6`)

### Parameters and configs

- **AC-29** The parameter schema of `margin_zone_e50` shall have `take_profit` (`mz0` or `mz100`, default `mz0`, category `Exit`), `early_exit` (boolean, default true, `Exit`), `zigzag_depth` (integer 2–100, default 12, `Entry`), `zigzag_deviation` (points, integer 0–10,000, default 5, `Entry`) and `zigzag_backstep` (integer 1–50, default 3, `Entry`). The ranges are **[P]**. (covers `B1.17`) *Changed after this spec was done, by B1-mz-e50-chain AC-1 (D-1), 2026-12-11: the schema adds `chain` (boolean, default false, `Entry`).*
- **AC-30** IF a `margin_zone_e50` config does not list exactly the timeframes `M1` and `H4`, THEN `bt run` shall exit 1 with `margin_zone_e50 needs timeframes M1 and H4` before any bridge request (D-10). (covers `B1.16`)
- **AC-31** IF a `margin_zone_e50` config's instrument is not EURUSD, GBPUSD or XAUUSD, THEN `bt run` shall exit 1 with `margin_zone_e50 supports EURUSD, GBPUSD, XAUUSD` before any bridge request (D-10). (covers `B1.16`)
- **AC-32** IF a `margin_zone_e50` config does not list the datasets `cme_margins` and `trading_calendar`, THEN `bt run` shall exit 1 with `margin_zone_e50 needs datasets cme_margins and trading_calendar` before any bridge request (D-10). (covers `B1.16`) *Changed after this spec was done, by fixes-2026-12-13 AC-23 (D-7), 2026-12-13: a config that leaves `datasets` out runs with the latest `cme_margins` and `trading_calendar`, as if it listed them unpinned; a config that lists `datasets` without both is still refused.*
- **AC-33** IF the run's broker profile has no `daily_close`, THEN `bt run` of a `margin_zone_e50` config shall exit 1 with `broker profile <id> has no daily_close` before any bridge request (D-10). (covers `ARCH-3.10`)
- **AC-34** The repo shall hold the nine configs `strategies/margin_zone_e50/<symbol>_<a|b|c>.json` for `eurusd`, `gbpusd` and `xauusd`: `a` with `take_profit: mz100` and `early_exit: false`, `b` with `mz0` and `false`, `c` with `mz0` and `true`. All nine have `risk.volume` 1.0, the period 2020-10-01 to 2026-09-30 and both datasets. The three configs of one symbol share one `costs` block: the bar spread with a floor at that symbol's median M1 spread for 2025, measured on the local price cache, which holds the same `MetaQuotes-Demo` M1 bars as the server's. (covers `B1.16`)

### CME margins

- **AC-35** The dataset definition `cme_margins` shall be `effective_dated`, scope `global`, key `product`, with the columns `product` (text, one of `EC`, `BP`, `GC`), `valid_from` (time) and `margin` (number, USD per contract). (covers `B1.7.1`, `BTS-1.15`)
- **AC-36** WHEN `bt data convert cme-margins <pdf>…` runs, it shall print a CSV with the header `product,valid_from,margin` and one row per product and business date, taken from the rows whose roll product code ends in `-01`. Each `valid_from` is 17:00 America/Chicago on that business date, written as UTC with `Z`, and rows are sorted by product, then by `valid_from` (D-4). (covers `B1.9`)
- **AC-37** WHEN `bt data convert cme-margins` reads the committed sample `tests/data/sources/cme-margins-gc.pdf`, its output shall contain the row `GC,2020-09-30T22:00:00Z,9300`. (covers `B1.9`)
- **AC-38** IF a PDF given to `bt data convert cme-margins` yields no `-01` row of EC, BP or GC, THEN the command shall exit 1 with `<file>: no CME margin rows found` and print no CSV. (covers `B1.9`)
- **AC-39** WHEN the output of `bt data convert cme-margins` is piped into `bt data import cme_margins -`, the import shall store a new version (`B1-reference-data` AC-11). (covers `B1.9`)

### Tests and deploy

- **AC-40** The golden case of `margin_zone_e50` shall run real EURUSD M1 bars within the size limit of `B1-execution` AC-45, with `cme_margins` and `trading_calendar` rows, and give at least one trade. (covers `B1.33`) *Changed after this spec was done, by B1-mz-e50-chain AC-21 (D-1), 2026-12-11: the golden case runs with `chain: true` for type version 2, on EURUSD 2022-02-02 to 2022-04-29 instead of 2022-10-02 to 2022-12-30, and its version 1 result is made again by version 1's code on those bars (D-8).*
- **AC-41** WHEN the strategy is given the zones and daily closes of source §10, it shall give E50 92.5, TP 90 and SL 104 for the short entry at 92, and E50 107.5, TP 110 and SL 96 for the long entry at 108. The closes 93 → 94 shall confirm the short's early exit, 93 → 92 shall clear its warning, and 93 → 92 → 94 → 95 shall confirm it only at 95. (covers `BTS-1.6`)
- **AC-42** WHEN a run is cut at a step time t, its orders, signals and used chart-element values up to t shall equal those of the full run (`backtester/main-spec` 4.8.3). (covers `ARCH-7.5`)
- **AC-43** WHEN `cme_margins` has been imported on the server and `./bt.sh server run strategies/margin_zone_e50/eurusd_c.json` runs, it shall exit 0 and store a run with at least one trade, whose record names the `cme_margins` and `trading_calendar` versions it read. (covers `B1.27`)
- **AC-44** WHEN `./bt.sh server rerun <run_id>` runs on the run of AC-43, the new run's `metrics.json` shall equal the original's. (covers `B1.27`, `BTS-1.10`)

## 6. Edge cases

- 6.1 XAUUSD's break covers `T_roll` → the close becomes known at the first step after the break (about 01:01 server), and the entry fills at that M1 bar's open (AC-8, D-7).
- 6.2 A run reaching past `trading_calendar`'s last day → those days are `unknown` (`B1-market-data` AC-40), so their closes are invalid and nothing enters there.
- 6.3 The first 100 H4 bars of a run (about 17 trading days) → no candidate (AC-3). MT5's chart, computed on all its history, can differ on the first leg; the founder compares later months.
- 6.4 A daily close exactly at E50 → no crossing with either neighbour (AC-17: strictly opposite sides).
- 6.5 Two closes on opposite sides of E50 but on different zone versions → no crossing: the first is not known after the newest version (AC-17).
- 6.6 A Friday close followed by a Monday close → consecutive, because the weekend has no M1 bars (AC-10). A holiday is the same.
- 6.7 A weekday with no M1 bars at all → no close, so the closes around it count as consecutive; the inferred calendar marks it `closed` too and cannot tell an outage from a holiday (guide 3.2). Accepted.
- 6.8 An entry rejected for `invalid_stops` (AC-20) or `insufficient_margin` → no trade; the zone version stays unused, and a later `true cross` on it may enter.
- 6.9 A take profit or stop loss fills before the early exit's `close` → the `close` is rejected `no_position` (`B1-execution` AC-25), and the trade has one exit.
- 6.10 An early exit confirmed at the run's last step → the engine closes the position `end_of_run`; the `early exit` signal shows it was confirmed.
- 6.11 A new candidate or zone version while a trade has a warning → the warning and the trade's levels stay (AC-23).
- 6.12 An H4 bar marked both high and low (an outside bar) → as the first extremum it becomes a low point; after the first point it neither starts a swing nor moves the candidate, as in MT5 (D-1).
- 6.13 The DST fall-back in New York → `T_roll` is one instant each day; the 25-hour server day still has one daily close.
- 6.14 A run starting before 2020-09-30 → `bt run` prints `B1-reference-data` AC-31's coverage warning, and candidates before the first margin value get no zone (AC-14).
- 6.15 The fill's own M1 bar → the position has its take profit but no stop loss until the next step (D-7).
- 6.16 An early exit filled at the step its confirming close became known → that close cannot start the next crossing (AC-19); two newer closes must.
- 6.17 A day with M1 bars that `trading_calendar` does not mark `open` (`unknown` after the calendar's last day) → its close is invalid (AC-9), so the closes around it are not consecutive (AC-10).

## 7. Non-functional requirements

- 7.1 Performance: per H4 bar, the ZigZag reads at most `zigzag_depth + zigzag_backstep` bars plus the points it recalculates, never the whole history; each M1 step costs the strategy constant time. The time and peak memory of AC-43 are measured once on the server and recorded in `backtester/INSIGHTS.md`.
- 7.2 Load on the terminal: none beyond `bt run` fetching ended M1 months the cache lacks (`ARCH-3.6`). The converter and the golden and unit tests use no bridge.
- 7.3 Observability: every rule that fires records a signal (AC-17, AC-22, AC-25–AC-27), so the founder can follow a run's decisions in `signals.parquet`.
- 7.4 Founder's acceptance: `implement`'s Finish report gives run C's link and the months to compare. The spec becomes `done` only after the founder has confirmed the ZigZag against the terminal's chart (D-1).

## 8. Inputs (provenance)

- 8.1 M1 bars and H4 bars built from them — [reused: `B1-market-data` AC-1, AC-5]
- 8.2 Open and closed broker days — [reused: `B1-reference-data` AC-40, `trading_calendar`]
- 8.3 CME margin PDFs — [external: CME Group website, downloaded by hand by the founder once per refresh, guide 4.2]
- 8.4 `cme_margins` rows — [deterministic: the converter of AC-36, from the PDFs]
- 8.5 Futures contract units — [deterministic: CME contract specs, guide 5.2]
- 8.6 ZigZag algorithm — [reused: MT5 `MQL5/Indicators/Examples/ZigZag.mq5` in the terminal, read once and reimplemented]
- 8.7 Daily close rule — [deterministic: the broker profile's `daily_close`]
- 8.8 Engine, simulated broker, costs, run store, rerun and golden harness — [reused: `B1-execution`, `B1-costs-margin`, `B1-run-store`]
- 8.9 M1 bars for server runs — [external: MT5 through the bridge, only the ended months the cache lacks, once per month]

## 9. Untrusted inputs

- 9.1 CME PDFs, downloaded by hand → text extracted and parsed into fixed columns; the product checked against EC, BP and GC, dates and amounts parsed strictly, any other row skipped; data, never instructions: never run, followed or shown unescaped.
- 9.2 Strategy configs → validated against the type's schema before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.3 Broker profile files → validated at load (`B0-mt5-bridge` AC-17), with the `daily_close` zone checked against the IANA database and its time as `HH:MM`; data, never instructions: never run, followed or shown unescaped.
- 9.4 MetaQuotes' `ZigZag.mq5` → read as a reference for the algorithm, not copied into the repo; data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** The ZigZag is MT5's `Examples\ZigZag` with `depth`, `deviation` and `backstep` (defaults 12, 5, 3), reimplemented in Python and computed after each closed H4 bar (founder, 2026-12-10). This is the definition B1.37 asks for:
  - **Parameters:** the three above.
  - **First direction:** the first marked extreme, as in MT5's "first extremum" mode, with nothing before 100 bars. A bar marked both ways (an outside bar) as the first extreme becomes a low.
  - **New swing:** an opposite marked extreme on a bar that is not marked both ways.
  - **Candidate update:** a strictly more extreme mark of the same kind on a bar that is not marked both ways.
  - **Candidate:** the newest point (AC-4).
  - **Check:** a test against a full recalculation (AC-1). The founder then compares run C's `ZigZag` line with the terminal's ZigZag(12,5,3) on EURUSD H4 over months of their choice. The terminal holds the same broker data our H4 bars are built from, and they match its own bars (`backtester/INSIGHTS.md`, 2026-12-08).
  - Why: the founder's charts are MT5 charts. Taking the newest point as the candidate is the source's "provisional candidate" (source §4).
  - Rejected: a threshold-reversal ZigZag — no chart to check it against. A list of the founder's pivots — none exists. An automated comparison through an MQL5 export script — compiling MQL5 under Wine for a one-off check.
- **D-2** The daily close is the last M1 close before the broker profile's `daily_close` time, which is 17:00 America/New_York for `MetaQuotes-Demo` (founder, 2026-12-10). The profile format of `B0-mt5-bridge` D-4 gains this optional field. This replaces `backtester/main-spec` 3.1.5's "the trading calendar defines the daily close" and strategy README 1.3's "00:00 Kyiv".
  - Why: the broker's rollover follows New York (`backtester/INSIGHTS.md`). The rule is set per profile, not hard-coded (source `margin-zones.md` §5.1).
  - Rejected: the D1 close — in the US/EU DST gap weeks it reads a price from an hour after the rollover, about 15 days a year, which source §5.2 forbids. The calendar's `break_start` — FX breaks are shorter than its 30-minute threshold (`B1-reference-data` AC-43). A strategy parameter — a time zone is not a parameter kind (`B1-strategy-sdk` D-6).
- **D-3** A zone takes the margin valid when its candidate version became known, and a margin change alone makes no new zone version (founder, 2026-12-10). This replaces source §4.4's rule that an FMZ/IMZ change creates a new version.
  - Why: from 2026-01-13 the GC margin changes every business day (guide 4.7). Each change would reset the crossing baseline, and XAUUSD would never enter.
  - Rejected: the source rule as written — no XAUUSD entries from 2026.
- **D-4** The margin that counts is the row CME's file marks `-01`, its front month. It applies from 17:00 America/Chicago on its business date (founder, 2026-12-10). This answers strategy README 5.1.
  - Why: EC and BP have one value for all contract months, and GC's months differ only from 2026-01-12 (guide 4.5–4.7). CME's advisories take effect after the close of business on the stated day (guide 4.8).
  - Rejected: a contract calendar with its own roll rule — there is no source of past last trading dates (guide 5.1).
- **D-5** `dFMZ = MM / contract unit`, with no NP parameter (founder, 2026-12-10). This answers strategy README 5.2 for the three symbols. For 6E it equals the source formula with NP = 2, because NP turns 6E's 0.00005 tick into 0.0001 steps. For GBPUSD it is twice the literal NP = 2 value, and for XAUUSD it is MM / 100 USD.
  - Why: it is the price move at which one contract loses its maintenance margin, which means the same for every contract.
  - Rejected: NP = 2 for every symbol — it halves the GBPUSD distance.
- **D-6** `cme_margins` is a `global` dataset holding the front month only. It is filled by `bt data convert cme-margins`, which extracts the PDFs' text with `pypdf`, and its CSV goes through `bt data import` (founder, 2026-12-10). This replaces guide 4.7's "keep every contract month" and 4.3's `pdftotext -layout`; `implement` updates guide 4.3, 4.7 and 5.4.
  - Why: the founder downloads the PDFs by hand on their own machine (CME refuses automated fetches), and the existing import validates and versions the data.
  - Why `pypdf`: pure Python, so the converter runs the same on any host and in the image. On the three files downloaded 2026-12-06 it gives 1,562 `-01` rows each, about 5.5 s per file.
  - Rejected: `bt data import` reading PDFs — a PDF parser in the generic import for one dataset. Every contract month — nothing reads them. A `pdftotext -layout` subprocess — poppler would be needed on every host and in the image.
- **D-7** An entry is a market order whose take profit MZ0 makes the broker refuse a fill at or beyond MZ0, in every variant (source §5 `entry_beyond_target`). At the next M1 step the strategy sets the stop loss `2E − MZ100` and the variant's take profit. The type therefore steps on M1 as well as H4 (founder, 2026-12-10).
  - Why: the stop needs the actual fill price (source §6), and this needs no engine change.
  - Rejected: an engine stop relative to the fill price — an engine feature for one formula. A stop from the daily close price — not the source's formula.
- **D-8** Runs A–C are parameters of one type, version 1 (`take_profit`, `early_exit`), with nine configs (founder, 2026-12-10).
  - Why: variants of one method are configs, not types (`docs/strategies/README.md` 1.4).
  - Rejected: three types — the same logic three times.
  - *Replaced in part by B1-mz-e50-chain D-1, 2026-12-11: the type is version 2, with run D as the parameter `chain`.*

- **D-9** A run's diagnostics are its signals and chart elements; the trade table gets no type-specific columns (founder, 2026-12-10).
  - Why: minimal first, and every type shares one trade schema (`B1-execution` AC-39).
  - Rejected: source §11's full trade record now — kept in the Later list (3.9).

- **D-10** The strategy reads the broker's rollover through its context, and a type declares its own config rules (founder, 2026-12-10):
  - **Context:** read-only `server_time` (the broker profile's server time rule) and `daily_close` (the profile's `daily_close`, or none), available in `setup` too. This extends `B1-strategy-sdk` AC-11.
  - **Timeframes:** a type may set `required_timeframes`; it then accepts exactly those timeframes, any other list gives its message (AC-30), and the config's JSON Schema lists them.
  - **Instruments and datasets:** a type may define `config_problem`, a check of the config's instruments and datasets that config validation runs after the generic checks; its message is printed as `<config file>: <field>: <message>` (AC-31, AC-32).
  - **Broker profile:** a type may set `needs_daily_close`; `bt run` checks it as soon as it has the run's broker profile, before any bridge request (AC-33).
  - Why: `T_roll` and broker days (AC-8) need the server time rule and the profile's `daily_close`, which the context did not offer. Checks the type declares run wherever a config is validated, so `bt run`, `bt rerun` and the config check of `./check.sh` (`B1-strategy-sdk` AC-7) all apply them.
  - Rejected: the whole broker profile as `ctx.profile` — it exposes symbol names and demo-expiry notes no strategy needs. Checks in `setup` — they run after bars are fetched, too late for AC-30–AC-33.
- **D-11** **[P]** Two valid daily closes are consecutive when no broker day between them has an M1 bar in the run (AC-10). This is how the spec reads source §5's "consecutive by the instrument's calendar"; `trading_calendar` still decides whether a close is valid (AC-9).
  - Why: `trading_calendar` is inferred from the same cached M1 bars, with `open` meaning at least one M1 bar (`B1-reference-data` AC-42), so both rules give the same days between. A day with no M1 bar brings no step, and the strategy reads the calendar only as of the step (`B1-strategy-sdk` AC-11), so the calendar rule would need a read of past days.
  - Rejected: no `open` day between in `trading_calendar` — a new SDK read of past calendar days for no change in result.

## 11. Open questions

_None._
