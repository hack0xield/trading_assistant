# B1: Margin Zone E50 chain: a child zone after each take profit, limit retest, run D

- Status: in progress
- Stage: `B1.32` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: `B1-mz-e50-core` D-8 in part: the type becomes version 2 with the parameter `chain` (D-1)

## 1. Problem and motivation

- 1.1 `B1-mz-e50-core` built runs A–C of `margin_zone_e50` (source rev 1). The founder's rev 2 adds run D, the chain: after each take profit, a new zone from the closed trade's E50 in the same direction, entered on a daily crossing or on a limit retest (source `eng/e50-near-tp-exit2c-chain.md` §14). Its main comparison is D against C (source §12).
- 1.2 This spec owns `B1.32` (`backtester/main-spec` 8.2.2). Once it is deployed, B1's "Done when" holds (`backtester/main-spec` 8.2.3).
- 1.3 Where the source assumes things the engine does not offer, this spec decides them: the price that picks the entry method (D-2), the same-bar case of a limit fill and MZ0 (D-3), and cancelling the limit when MZ0 is reached first (D-6).
- 1.4 The user is the admin (the founder), who runs D next to C and follows each chain in a run's signals, orders and chart elements.

## 2. Goals

- 2.1 A boolean parameter `chain` on `margin_zone_e50`, which goes to version 2. With `chain` false, runs are the same as version 1 (D-1).
- 2.2 With `chain` true: a child zone after each take profit, regular or child, with the entry method chosen once when the zone is created (limit, daily or ended), the limit cancelled when MZ0 comes first, and the priority rules of source §14.4.
- 2.3 Three configs `<symbol>_d.json`, a golden case on run D whose result holds chain trades, and tests for the source's example (§14.5) and checks (§14.7).
- 2.4 Deployed: run D on EURUSD runs on the server and `bt rerun` reproduces it.

## 3. Non-goals

- 3.1 `B1.24` — the source's conservative scenario for a limit fill and MZ0 in one M1 bar (cancel the order), and its fill-first sensitivity run. One same-bar rule applies (D-3, `B1-execution` D-2).
- 3.2 `B2.2` — drawing `Chain zone`, and breaking a line where it has no value. The elements are recorded now (AC-19) and drawn by `B2-run-viewer`. Until then the viewer joins `Chain E50` across the time between chains (D-4).
- 3.3 `B5.5` — comparing runs C and D side by side. Each run has its own metrics (D-7).
- 3.4 `B1.14` — shared parts stay with `B1-shared-parts`.
- 3.5 Later: source §14.6's records and breakdowns (chain and parent IDs per trade, results by chain depth, counts of limit placements, fills and cancellations, regular signals missed because of a child trade), a diagnostic run of D without the limit mode, and a mode where children take the current margin instead of inherited distances (source §14.1).
- 3.6 Real-data cover of the child mode `limit` — full runs of 2020-10-01 to 2026-09-30 on `local` made 23 chain zones (EURUSD 12, GBPUSD 3, XAUUSD 8), none of them `limit`: a limit needs the take-profit minute's bid close beyond the child's E50, 0.05 × dFMZ past the take profit (about 10 pips on EURUSD). AC-11–AC-14 and AC-20 cover the mode on synthetic bars (founder, 2026-12-11).

## 4. User stories

- 4.1 As the admin, I run `eurusd_c` and `eurusd_d` over 2020-10-01 to 2026-09-30 and compare their metrics.
- 4.2 As the admin, I open run D's link and find each chain from its `chain zone` signal, its limit order or `chain cross`, and the `Chain E50` line.

## 5. Acceptance criteria

### Parameter, version and configs

- **AC-1** The parameter schema of `margin_zone_e50` shall add `chain` (boolean, default false, category `Entry`), and the type's version shall be 2 (D-1). (covers `B1.17`, `B1.18`)
- **AC-2** The repo shall hold the three configs `strategies/margin_zone_e50/<symbol>_d.json` for `eurusd`, `gbpusd` and `xauusd`, each equal to that symbol's `_c` config with `chain: true` added. (covers `B1.16`, `B1.32`)
- **AC-3** WHERE `chain` is false, the strategy shall give the same orders, signals, chart elements, trades and metrics as version 1; the golden case run with `chain: false` shall equal the version 1 result of the same case, which version 1's code made (D-1, D-8). (covers `B1.18`, `B1.33`)

### Child zone

- **AC-4** WHERE `chain` is true, WHEN the strategy sees at step T that a position closed with exit reason `take_profit`, it shall create one child zone known at T, in that trade's direction, with the trade's origin E50 as its anchor, and the distances `|anchor − MZ0|` and `|anchor − MZ100|` of the trade's origin zone as its dFMZ and dIMZ. Its MZ0, MZ50, MZ100 and E50 follow `B1-mz-e50-core` AC-13 and are not rounded (source §14.1). (covers `B1.32`, `BTS-1.6`)
- **AC-5** The strategy shall give a child zone the depth 1 when its parent trade entered on a regular zone, and the depth of the parent's zone plus 1 when it entered on a child zone. (covers `B1.32`)
- **AC-6** IF a position closes with exit reason `stop_loss`, `signal` or `end_of_run`, THEN the strategy shall create no child zone, and any chain the trade belonged to ends. (covers `B1.32`, `BTS-1.6`)
- **AC-7** WHEN a child zone is created, the strategy shall take P as the bid close of the newest M1 bar closed at T (D-2) and choose its mode once: `limit` when P lies strictly between E50 and MZ0, `daily` when P is at E50 or on the anchor's side of it, and `ended` when P is at MZ0 or beyond it in the zone's direction (source §14.2). (covers `B1.32`, `BTS-1.6`)
- **AC-8** WHEN a child zone is created, the strategy shall record the signal `chain zone` at its E50 with the text `depth <n>, <mode>, MZ0 <price>, MZ100 <price>`, prices rounded to the instrument's digits. (covers `B1.36`, `BTS-1.35`)
- **AC-9** IF a child zone's mode is `ended`, THEN the strategy shall record the signal `chain target reached` at P with the text `at creation`, and the chain ends. (covers `B1.32`, `B1.36`)
- **AC-10** WHILE `chain` is true, the strategy shall hold at most one child zone that is pending (mode `limit` or `daily`, no trade yet) or has an open trade. (covers `B1.32`)

### Limit mode

- **AC-11** WHEN a child zone is created in mode `limit`, the strategy shall place at T a sell limit for a short or a buy limit for a long at its E50, with `tp` its MZ0, both rounded to the instrument's digits, and no `sl` or expiry (source §14.3). (covers `B1.20`, `B1.32`)
- **AC-12** WHILE a child limit is pending, WHEN an M1 bar closed at a step reaches the child's MZ0 on the bid (a bid low at or below MZ0 for a short, a bid high at or above it for a long) and the order has not filled, the strategy shall cancel the order at that step and record the signal `chain target reached` at MZ0 rounded with the text `before fill`, and the chain ends (D-6). (covers `B1.32`, `BTS-1.6`)
- **AC-13** IF the simulated broker rejects a child limit's fill for `insufficient_margin`, THEN the strategy shall end the chain with no trade (source §14.3). (covers `B1.32`)
- **AC-14** WHEN a child limit fills inside an M1 bar that also reaches its take profit, the run shall keep the trade, fill no take profit in that bar and set the trade's `ambiguous` to true (`B1-execution` AC-30, AC-31; D-3). (covers `B1.24`, `B1.32`)

### Daily mode

- **AC-15** WHILE a child zone in mode `daily` is pending, WHEN two consecutive valid daily closes, both known strictly after the child's known time, lie strictly on opposite sides of its E50 and the move is toward the zone, the strategy shall record the signal `chain cross` at the second close's price and place a market order in the zone's direction at that step, with take profit the child's MZ0 rounded to the instrument's digits and no stop loss (`B1-mz-e50-core` AC-8–AC-10, AC-18). (covers `B1.32`, `BTS-1.6`)
- **AC-16** IF a `chain cross` entry is rejected (`invalid_stops` at or beyond MZ0, `insufficient_margin`), THEN the child zone shall stay pending in mode `daily`, and a later `chain cross` on it may enter (source §14.2). (covers `B1.32`)

### Child trades

- **AC-17** WHEN a child entry fills at price E, the strategy shall handle the trade as `B1-mz-e50-core` AC-21–AC-23 and AC-25–AC-28 handle a regular one, with the child's levels: stop loss `2E − MZ100`, take profit per `take_profit`, the early exit against the child's E50, starting with no warning. (covers `B1.32`, `BTS-1.6`)

### Priority

- **AC-18** WHILE a child zone is pending, WHEN a regular `true cross` comes on which `B1-mz-e50-core` AC-18 and AC-19 would enter if no child were pending, the strategy shall cancel the child's limit, if any, record the signal `chain superseded` at the second close's price, end the chain, and place the regular entry. A child `chain cross` at the same step places no entry (D-5). (covers `B1.32`, `BTS-1.6`)
- **AC-19** WHERE `chain` is true, the type shall declare the line `Chain E50` and the zone `Chain zone`; WHILE a child zone is pending or has an open trade, the strategy shall record its E50 and its zone from MZ100 to MZ0 at the step it is created and at each H4 close (D-4). (covers `B1.34`, `BTS-1.32`)

### Tests and deploy

- **AC-20** WHEN the strategy is given source §14.5's short parent (anchor 100, dFMZ 10, dIMZ 11, take profit at 90), the child shall have anchor 94.75, MZ0 84.75, MZ100 83.75, MZ50 84.25 and E50 89.50; P = 90 shall give mode `daily`, P = 89 a sell limit at 89.50, and a fill at 89.50 a take profit of 84.75 and a stop loss of 95.25. The long mirror (anchor 100) shall give E50 110.50, MZ0 115.25, MZ100 116.25, a buy limit at 110.50 for P = 111, and a stop loss of 104.75 for a fill at 110.50. (covers `B1.33`, `BTS-1.6`)
- **AC-21** The golden case of `margin_zone_e50` version 2 shall run real EURUSD M1 bars of the broker days 2022-02-02 to 2022-04-29 with `chain: true`, and its result shall hold a trade entered on a `chain cross` that closes `take_profit`, a `chain zone` signal of depth 2, and a trade entered on a `chain cross` that closes `stop_loss` (D-1, D-8). (covers `B1.33`)
- **AC-22** WHERE `chain` is true, WHEN a run is cut at a step time t, its orders, signals and used chart-element values up to t shall equal those of the full run (`backtester/main-spec` 4.8.3). (covers `ARCH-7.5`)
- **AC-23** WHEN `./bt.sh server run strategies/margin_zone_e50/eurusd_d.json` runs, it shall exit 0 and store a run with at least one `chain zone` signal, whose record gives `margin_zone_e50` version 2. (covers `B1.27`, `B1.32`)
- **AC-24** WHEN `./bt.sh server rerun <run_id>` runs on the run of AC-23, the new run's `metrics.json` shall equal the original's. (covers `B1.27`, `BTS-1.10`)

## 6. Edge cases

- 6.1 A take profit and a regular `true cross` at the same step → no regular entry: the first close of the pair was known before the exit (`B1-mz-e50-core` AC-19).
- 6.2 A daily close at the step the child is created → not part of a `chain cross`: it is not known strictly after the child (AC-15).
- 6.3 A child in mode `daily` whose price later moves between E50 and MZ0 → stays `daily`; the mode is chosen once (AC-7, source §14.2).
- 6.4 A regular `true cross` the gate refuses (zone version used, a close known before the last exit) → the child stays pending (AC-18).
- 6.5 A regular entry placed after superseding a child, then rejected beyond MZ0 or for margin → the chain is not restored (AC-18, source §14.4.3).
- 6.6 A new ZigZag candidate or zone version while a child is pending → the child and its limit stay (source §14.4.2).
- 6.7 A child trade that exits early with a profit, or closes after `invalid trade geometry` → exit reason `signal`, so no child (AC-6).
- 6.8 A child limit still pending at the end of the run → the simulated broker cancels it `end_of_run` (`B1-execution` AC-33); no trade.
- 6.9 A bar that opens on the anchor's side of a child's E50 (above it for a short, below it for a long) → the limit fills at the open, better than E50 (`B1-execution` AC-11). A limit therefore always fills on the anchor's side of MZ0, so its take profit is always valid and the broker never rejects it `invalid_stops` (AC-13).
- 6.10 A `false cross` on a child's E50 (away from the zone) → no signal, no entry.
- 6.11 XAUUSD's daily margin changes → a chain keeps its inherited distances (AC-4); only regular zones read `cme_margins`.
- 6.12 `chain: true` with `take_profit: mz100` → children follow the same `take_profit` and `early_exit` (AC-17); no config uses this combination.
- 6.13 A long chain → no depth limit; each new child needs a take profit, so depth is bounded by the run's trades.

## 7. Non-functional requirements

- 7.1 Performance: a child zone adds constant work per M1 step. Run D's time and memory stay within those of run C plus the extra trades.
- 7.2 Load on the terminal: none beyond `bt run` fetching ended M1 months the cache lacks (`ARCH-3.6`). The golden and unit tests use no bridge.
- 7.3 Observability: every chain event records a signal (AC-8, AC-9, AC-12, AC-15, AC-18); limit placements, fills and cancellations are in `orders.parquet`.

## 8. Inputs (provenance)

- 8.1 Zones, daily closes, entries, exits and configs of runs A–C — [reused: `B1-mz-e50-core`]
- 8.2 M1 bars and the bid close P — [deterministic: the run's cached M1 bars, `B1-market-data`]
- 8.3 `cme_margins` and `trading_calendar` — [reused: `B1-mz-e50-core` AC-35, `B1-reference-data`]
- 8.4 Limit orders, the same-bar rule and the end-of-run cancel — [reused: `B1-execution` AC-11, AC-29–AC-31, AC-33]
- 8.5 Golden case bars and dataset rows — [deterministic: the `local` Parquet cache, EURUSD M1 2022-02 to 2022-04, and the `cme_margins` and `trading_calendar` rows of those days, exported once (D-8)]
- 8.6 M1 bars for server runs — [external: MT5 through the bridge, only the ended months the cache lacks; none beyond run C's]
- 8.7 Version 1 result of the golden case — [deterministic: version 1's code at commit `2abe151`, run once on the case by the golden harness (D-8)]

## 9. Untrusted inputs

- 9.1 Strategy configs → validated against the type's schema before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** Run D is the parameter `chain` of the same type, which goes to version 2; the golden case runs with `chain: true` on a window whose result holds chain trades (D-8), and a test shows `chain: false` gives the version 1 result (founder, 2026-12-11). This replaces `B1-mz-e50-core` D-8's "version 1".
  - Why: the golden result then holds a chain trade's take profit, a depth-2 child and a chain trade's stop loss (AC-21), so a later change to the chain logic fails the golden test. The `chain: false` test shows runs A–C are unchanged.
  - Rejected: keep version 1 with the golden case on run C — the chain would be tested only on synthetic bars. A separate type — the same logic twice (`docs/strategies/README.md` 1.4).
- **D-2** P, which picks a child's mode, is the bid close of the newest M1 bar closed at the step where the strategy sees the take profit (founder, 2026-12-11).
  - Why: source §14.2 asks for the price stream of the daily signals, which are bid M1 closes; the take profit filled in that bar, and the strategy steps on every M1 close.
  - Rejected: the take-profit fill price — a short's fill is on the ask, and a fill is not a quote. The next bar's open — not known at the step.
- **D-3** A child limit fill and MZ0 in one M1 bar follow the engine's same-bar rule: the limit fills, its take profit does not fill in that bar, and the trade is flagged `ambiguous` (founder, 2026-12-11). This replaces source §14.3's main scenario, which cancels the order.
  - Why: one same-bar rule for every run (`B1-execution` D-2); the flagged trade never becomes a guaranteed profit (source §14.7.7). The case is rare: E50 lies 0.475 × dFMZ from MZ0, about 100 pips on EURUSD (E50 is about 110 pips from the anchor, `backtester/INSIGHTS.md`), which one M1 bar seldom covers.
  - Rejected: a cancel level on pending orders in the simulated broker — an engine feature and a second same-bar rule for one case.
- **D-4** Child zones are recorded now as `Chain E50` (line) and `Chain zone` (zone); drawing zones and breaking lines at gaps belong to `B2-run-viewer` (founder, 2026-12-11).
  - Why: the founder sees chains on the chart once the viewer draws them, and the run already holds what it needs.
  - Rejected: no chart elements — chains visible only in signals. A viewer change here — a web change in a strategy spec.
- **D-5** A regular entry supersedes a pending child only when `B1-mz-e50-core` AC-18 and AC-19 would let it enter; a regular and a child crossing at the same step enter on the regular one (founder, 2026-12-11). This is how the spec reads source §14.4.3's "allowed".
  - Why: a crossing that would not enter has no entry to take priority with.
  - Rejected: any regular `true cross` cancels the child — a refused crossing would end chains for nothing.
- **D-6** The strategy cancels a child limit at the first step whose M1 bar reaches MZ0 on the bid without a fill; the cancel applies before the next bar (`B1-execution` AC-17) (founder, 2026-12-11).
  - Why: the type steps on every M1 close, so only the same-bar case of D-3 is left; the bid is the stream P and the daily closes use.
  - Rejected: the ask for a short, where its take profit fills — two streams for one rule. An engine cancel level — see D-3.
- **D-7** Comparing D with C uses each run's own metrics; chain diagnostics are signals, orders and chart elements, with no new trade columns (founder, 2026-12-11). This extends `B1-mz-e50-core` D-9.
  - Why: minimal first; source §14.6's breakdowns are in the Later list (3.5).
  - Rejected: §14.6's records now — new trade columns for one type (`B1-execution` AC-39).

- **D-8** One golden set: the one golden case moves to EURUSD broker days 2022-02-02 to 2022-04-29 (M1 months 2022-02 to 2022-04, about 1.56 MB zstd), and its version 1 result, the `v1/engine-<n>/` files and AC-3's hashes of orders, signals and elements, is made once by version 1's code (commit `2abe151`) on those bars; it replaces the result of the 2022-10..12 case (founder, 2026-12-11).
  - Why: every stored result is then of the bars in the repo. The window reproduces run D's 2022 trades (local run `01M9H6Y1Y8R1JFBKQSGWG6FQCF` against run D `01M9H4TNT67RX1HT6TRP45P8Z9`): a long closed `signal`, a regular short's take profit, a `chain cross` trade's take profit, and a depth-2 `chain cross` trade's stop loss. A window from 2022-03-01 gives one trade: the ZigZag needs 100 H4 bars and builds its own legs (`B1-mz-e50-core` AC-3). This is the only rewrite of a stored result, made by the version's own code; `B1-execution` D-10 forbids rewriting by the current code, which would let a logic change pass. The window has no `chain superseded` and no limit child; AC-18 and AC-11–AC-14 cover those on synthetic bars (3.6).
  - Rejected: the 2022-10..12 case — a regular entry supersedes both its children, so its chain result equals version 1's. A second golden case per type — changes the harness and `B1-execution` AC-45, D-10 for one type. Comparing orders and signals in the golden test — an engine-wide format change that covers no chain trade on the old window. Keeping the old bars only for AC-3 — two bar files, and a version result of bars the golden test no longer runs.

## 11. Open questions

_None._
