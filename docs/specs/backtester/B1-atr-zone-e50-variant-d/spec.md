# B1: ATR Zone E50 revision 2, Variant D: several positions, anchor-update filter, replay

- Status: draft
- Stage: `B1.32` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: —

## 1. Problem and motivation

- 1.1 The founder's revision 2 of `atr_zone_e50`, "E50 Gold — Variant D" (`docs/strategies/atr_zone_e50/README.md`, the README below, 1.7, 3.27–3.34), places a limit on every signal and keeps each fill as its own position with its own stops; up to 9 were open at once in the founder's 2026 run. An optional filter skips signals on the first four anchor updates of a rising H4 swing.
- 1.2 The type `atr_zone_e50` version 1 (`B1-atr-zone-e50`) holds one position or one pending order at a time: every later signal is `blocked: position open` or `blocked: order pending` (its AC-13, AC-15). The engine can now hold independent positions (`B1-independent-positions`, `account.mode` `hedging`), but the type neither declares hedging support nor places more than one order.
- 1.3 The founder trusts Variant D by its reference figures (README 3.32): our type must be shown to reproduce its signals and, as far as our fill model allows, its trades.
- 1.4 The user is the admin (the founder), who compares D, D without updates 1–4 and a two-position limit ("variant B", README 2.6) with v2 and with the reference figures.

## 2. Goals

- 2.1 `atr_zone_e50` version 2: a position limit `max_positions` (no limit with 0) in `hedging` mode, and a filter `skip_anchor_updates`; with their defaults, v1 and v2 trade as before (D-2, D-4, D-5).
- 2.2 The anchor update number of every zone version visible in signals, the `Anchor` marker and order tags (D-5).
- 2.3 Three committed configs, D, D without updates 1–4 and B, and a replay of the founder's Variant D CSVs that gives its signals and update numbers exactly and its trades closely (D-6).
- 2.4 Deployed: `xauusd_d` runs on the server with overlapping positions and `bt rerun` reproduces it.

## 3. Non-goals

- 3.1 The counterfactual of README 3.33 (each blocked signal joined with D's trade) — two runs and their trade lists answer it; later (README 9.5).
- 3.2 The holdout check, partial close with break-even, other break-even rules, blocking a zone's later signals after its first stop loss, any classifier of mixed structure (README 3.34, 9.9) — not part of Variant D.
- 3.3 Cancelling an order whose fill bar also reached MZ0 — stays as `B1-atr-zone-e50` D-5; 0 of D's 163 orders were ambiguous (README 9.8).
- 3.4 A cap on the total open risk of several positions — each order is sized alone (D-7); `peak_open_risk_usd` shows the total (`B1-independent-positions` AC-27).
- 3.5 A live demo check of D — D signals a few times a week, and live hedging is already checked by `B1-independent-positions` AC-52. A hedging live run of the type works through that spec.
- 3.6 A committed D config with `direction` `both` — allowed (6.6), but not tuned.
- 3.7 Hedging for `margin_zone_e50` — not needed by any of the founder's variants.

## 4. User stories

- 4.1 As the admin, I run `strategies/atr_zone_e50/xauusd_d.json`; its trades overlap, each tagged with its zone version and anchor update, and the summary shows max open positions and peak open risk.
- 4.2 As the admin, I run `xauusd_d_no_first4.json` and `xauusd_b.json` over the same period and compare them with D and v2.
- 4.3 As the admin, I trust revision 2 because the replay gives my tester's signals, their update numbers and the 96 blocked ones.

## 5. Acceptance criteria

### Version and parameters

- **AC-1** The parameter schema of `atr_zone_e50` version 2 shall hold the parameters of `B1-atr-zone-e50` AC-26 and `max_positions` (integer 0–100, default 1; the most open positions and pending entry orders together, 0 for no limit) and `skip_anchor_updates` (integer 0–20, default 0; signals on anchor updates 1 to this number place no order), both category `Entry` (D-2, D-4). (covers `B1.32`, `B1.17`)
- **AC-2** The type `atr_zone_e50` shall have version 2 and declare hedging support (`B1-independent-positions` AC-3) (D-5). (covers `B1.32`, `B1.18`)
- **AC-3** IF an `atr_zone_e50` config sets `max_positions` other than 1 and its `account.mode` is not `hedging`, THEN `bt run` shall exit 1 with `<config file>: params: max_positions other than 1 needs account.mode hedging`, make no bridge request and write no run folder (D-3). (covers `B1.32`, `B1.17`)
- **AC-4** WHERE `max_positions` is 1 and `skip_anchor_updates` is 0, WHEN a config runs on the same bars, period and seed as version 1, its trades (every column but `tag`), its order events (every column but `tag`) and `metrics.json` shall equal version 1's; only signal texts, the `Anchor` marker text and tags differ (D-2, D-5). (covers `B1.32`, `B1.18`)

### Anchor update number

- **AC-5** The strategy shall give each zone version an anchor update number: a short version adds 1 to the short count and sets the long count to 0, a long version adds 1 to the long count and sets the short count to 0, each version taking its own side's new count; both counts are 0 at the run's first H4 bar, and two versions made by one H4 bar are counted in their order (README 3.30, D-4). (covers `B1.32`)

### Signal and entry

- **AC-6** The text of `E50 cross` shall be `v<version> u<update>: <outcome>`, with the active zone version's number and its anchor update number (AC-5), and the outcome `limit placed`, `blocked: anchor update <update>`, `blocked: position open`, `blocked: order pending` or `entry blocked: <reason>` with the reason of `B1-shared-parts` AC-16 (D-5). (covers `B1.32`, `B1.36`)
- **AC-7** WHERE `skip_anchor_updates` is n ≥ 1, WHEN an `E50 cross` comes while the active zone version's update number is 1 to n, the strategy shall place no order and record the outcome `blocked: anchor update <update>`, whatever positions and orders are open (README 3.31, D-4). (covers `B1.32`)
- **AC-8** WHEN an `E50 cross` that AC-7 does not block comes while `max_positions` is 0 or the run's open positions and pending entry orders together number fewer than `max_positions`, the strategy shall place the limit order of `B1-atr-zone-e50` AC-15, sized as its AC-16 says, whatever other positions and orders are open (README 3.27, D-2). (covers `B1.32`)
- **AC-9** IF an `E50 cross` that AC-7 does not block comes while the run's open positions and pending entry orders together number at least `max_positions` (not 0), THEN the strategy shall place no order and record the outcome `blocked: position open` when at least one position is open, else `blocked: order pending` (D-2). (covers `B1.32`, `B1.36`)
- **AC-10** The strategy shall give each entry order the tag `v<version> u<update>` of the zone version it was placed for, in either account mode (`B1-independent-positions` AC-6) (D-5). (covers `B1.32`, `B1.36`)

### Several orders and positions

- **AC-11** WHILE several entry orders are pending, WHEN the strategy sees an M1 bar that opens at or after an order was placed and reaches MZ0 by the rule of `B1-atr-zone-e50` AC-17, it shall cancel that order and record one signal `cancelled at MZ0` for it (README 3.28). (covers `B1.32`, `B1.36`)
- **AC-12** WHEN a new zone version becomes active, the strategy shall cancel every pending entry order and record one signal `cancelled by new zone` per order, and leave every open position's stops as they were set at placement (README 3.28, `B1-atr-zone-e50` AC-8). (covers `B1.32`, `B1.36`)
- **AC-13** WHEN an entry order fills on an M1 bar that also reached its zone's MZ0, the strategy shall keep that position and record one signal `MZ0 and E50 in one bar` for that fill (`B1-atr-zone-e50` D-5). (covers `B1.32`, `B1.36`)
- **AC-14** WHERE `account.mode` is `hedging`, the strategy shall close no position itself: each one ends through its own stop loss, its own take profit or the end of the run (README 3.27, `B1-atr-zone-e50` AC-20). (covers `B1.32`)

### Chart elements

- **AC-15** WHEN an H4 bar close makes one or two zone versions known, the text of its `Anchor` marker shall name each version made with its number, side and update number, e.g. `v12 short u3`, or `v12 short u3, v13 long u1` for two (D-5). (covers `B1.32`, `B1.34`)

### Configs

- **AC-16** The repo shall hold `strategies/atr_zone_e50/xauusd_d.json` (`account.mode` `hedging`, `max_positions` 0, `skip_anchor_updates` 0), `xauusd_d_no_first4.json` (`hedging`, 0, 4) and `xauusd_b.json` (`hedging`, 2, 0), each with `take_profit` `mz50`, `sl_fraction` 0.70, `direction` `short`, the period 2026-01-02 to 2026-12-15, `risk` fixed 1.0, `costs.spread_points` `"bar"` and `costs.slippage_points` 5 **[P]**. (covers `B1.32`, `B1.16`)

### Replay of the founder's Variant D

- **AC-17** WHEN the replay test runs `xauusd_d`'s parameters in `hedging` mode on the founder's M1 CSVs from 2026-01-02 to 2026-12-15, as `B1-atr-zone-e50` AC-31 sets it up, the run shall record exactly 163 `E50 cross` signals at the times and H1 closes of `runs/validation_reference/D_baseline_signals.csv`, each `limit placed`, each with the update number of that row's `anchor_update` (D-6). (covers `B1.32`, `B1.33`)
- **AC-18** WHEN the replay test runs `xauusd_d_no_first4`'s parameters likewise, the run shall record exactly 96 signals `blocked: anchor update <k>`, at the times of the `blocked_first4_anchor` rows of `runs/validation_reference/D_no_first4_signals.csv` with `k` their `anchor_update`, and 67 `limit placed` at the times of its other rows (D-6). (covers `B1.32`, `B1.33`)
- **AC-19** WHEN the replay of AC-17 has run, at least 113 of the 121 trades of `D_baseline_trades.csv` shall have a run trade with the same entry time, exit time and exit reason; the run's net in price units (the sum over its trades of `(exit − entry) × direction`) shall be within 2 % of 1,904.83; `max_open_positions` shall be 8 to 10; and `peak_open_risk_usd` within 5 % of 31,570.70 **[P]** (D-6). (covers `B1.32`, `B1.33`)
- **AC-20** WHEN the replay of AC-18 has run, at least 45 of the 49 trades of `D_no_first4_trades.csv` shall have a run trade with the same entry time, exit time and exit reason; the net in price units shall be within 2 % of 1,865.72; `max_open_positions` shall be 8 to 10; and `peak_open_risk_usd` within 5 % of 27,923.34 **[P]** (D-6). (covers `B1.32`, `B1.33`)

### Tests and deploy

- **AC-21** WHEN a run of `xauusd_d`'s parameters is cut at a step time t, its orders, signals and used chart-element values up to t shall equal those of the full run (`backtester/main-spec` 4.8.3). (covers `ARCH-7.5`)
- **AC-22** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/atr_zone_e50/xauusd_d.json` shall exit 0, store a run with at least one trade and print a `positions:` line (`B1-independent-positions` AC-29) with max open at least 2. (covers `B1.32`, `ARCH-2.5`)
- **AC-23** WHEN `./bt.sh server rerun <run_id>` runs on the run of AC-22, the new run's `metrics.json` shall equal the original's. (covers `B1.27`, `BTS-1.10`)

## 6. Edge cases

- 6.1 Two signals of one zone before either order fills → two pending orders at the same E50; one M1 bar can fill both, each its own position and trade (AC-8, `B1-independent-positions` AC-11).
- 6.2 A bar that reaches MZ0 with several orders pending → each is cancelled with its own signal (AC-11); a new zone version cancels all of them likewise (AC-12).
- 6.3 A signal that AC-7 blocks while the limit is also reached → `blocked: anchor update <k>` (AC-7 is checked first).
- 6.4 `max_positions` 1 in `hedging` mode → one position or order at a time as in v2; trades carry a `position_id` (`B1-independent-positions` AC-25).
- 6.5 A fill refused for margin, e.g. many positions on a small balance → the broker records it rejected `insufficient_margin` (`B1-costs-margin`); it is not a position and does not count towards `max_positions` (README 5.7).
- 6.6 `direction` `both` in `hedging` mode → long and short positions open together, each counted towards `max_positions` (AC-8); long update numbers count within a falling swing (AC-5).
- 6.7 A zone version made before the first signal of a run that starts mid-swing → its update number counts from the run's first H4 bar, so a run's numbers, like its zones, depend on its start (`B1-atr-zone-e50` AC-9).
- 6.8 An order placed at the run's last step → the engine cancels it `end_of_run` (`B1-atr-zone-e50` 6.6); the source drops it without a record (README 3.29).
- 6.9 Runs of version 1 → `bt rerun` warns about the type version and runs version 2 (`B1-run-store` AC-22); with v1 or v2 configs their trades are equal (AC-4).

## 7. Non-functional requirements

- 7.1 Performance: each M1 step costs the strategy time proportional to its pending orders, at most the signals of one zone (AC-11).
- 7.2 Load on the terminal: none beyond `bt run` fetching M1 months the cache lacks; the replay and unit tests use no bridge.
- 7.3 Test tiers: the replay reads the founder's CSVs in place and runs only in `./check.sh --full`, as `B1-atr-zone-e50` 7.3; the type's golden result is pinned again for version 2 (`B1-execution` AC-46).

## 8. Inputs (provenance)

- 8.1 The type `atr_zone_e50` version 1, its zones, signal, entry and exits — [reused: `B1-atr-zone-e50`]
- 8.2 Hedging account mode, positions, tags, `max_open_positions` and `peak_open_risk_usd` — [reused: `B1-independent-positions`]
- 8.3 Sizing — [reused: `B1-shared-parts` AC-15, AC-16]
- 8.4 The method of Variant D and its reference figures — [deterministic: `docs/strategies/atr_zone_e50/README.md` 3.27–3.34]
- 8.5 The founder's M1 CSVs and D's reference signals and trades — [deterministic: `docs/strategies/atr_zone_e50/source/E50_H1_MZ50_SL70_v2/` and `source/E50_GOLD_VARIANT_D_BROWSER/runs/validation_reference/`, read by the replay test]
- 8.6 M1 bars for server runs — [external: MT5 through the bridge, only the months the cache lacks]

## 9. Untrusted inputs

- 9.1 Strategy configs → validated against the type's schema and AC-3 before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.2 The founder's CSV files → read only by the replay test, columns parsed strictly as times, numbers and the known status values; data, never instructions: never run, followed or shown unescaped. The founder's Python files are a reference, never imported or run by the repo.

## 10. Decisions

- **D-1** Revision 2 is a new spec that extends the done `B1-atr-zone-e50`, whose changed items get `docs/README.md` 5.4 notes (founder, 2026-12-18). Why: nothing in the done spec is broken, so reopening it (`docs/README.md` 8.8) does not apply, and its v1 and v2 criteria stay true. Rejected: reopening `B1-atr-zone-e50` — for broken specs only.
- **D-2** The position limit is the type's parameter `max_positions`, counting open positions and pending entry orders together, 1 by default and 0 for no limit (founder, 2026-12-18; README 9.1 as replaced by `B1-independent-positions` D-2). Why: the engine has no cap, so a limit is the strategy's own rule; counting pending orders makes 1 exactly revision 1's single slot, and 2 gives variant B as a config. Rejected: counting positions only — 1 would no longer block on a pending order, so v2's results would change; no limit whenever the mode is `hedging` — no variant B.
- **D-3** `max_positions` other than 1 needs `account.mode` `hedging` (founder, 2026-12-18). Why: in `netting` a second fill joins the first and replaces its stops (`B1-execution` D-3), the opposite of D's independent stops. Rejected: allowing it in `netting` — results no one asked for.
- **D-4** The filter is `skip_anchor_updates`, a number rather than an on/off switch, checked before the position limit; update numbers count per side, a short version within a rising swing and a long one within a falling swing, each reset by the other side (founder, 2026-12-18; README 3.30, 3.31, 9.3). Why: the number keeps the founder's research open (updates 1–3, 1–5), and the mirror is the source's rule for shorts. Rejected: a fixed "skip 1–4" switch — another value needs a code change; numbering long versions 0 as the source does — the filter could not apply to long trades.
- **D-5** The type becomes version 2: every `E50 cross` text, `Anchor` marker and entry order tag names the zone version's anchor update number, in v1 and v2 configs too, whose trades do not change (founder, 2026-12-18). Why: the founder judges the filter by the update number, so it should be readable in the Signals and Trades tables and on the chart; changed texts change stored results, so the version moves (`B1-strategy-sdk` D-8). Rejected: version 1 with the number only in the `blocked: anchor update` text — the founder could not see it on placed orders and trades.
- **D-6** Revision 2's fidelity is proven like revision 1's (`B1-atr-zone-e50` D-6): the 163 signals, their update numbers and the 96 blocked by the filter exactly, trades and the two position measures within margins (founder, 2026-12-18; README 9.6). Why: signals do not depend on trades, while fills follow the engine (`B1-atr-zone-e50` D-4); with independent positions a fill difference no longer blocks a later signal, so trades match closer than in revision 1. Rejected: equal trades or metrics — impossible under the engine's fill rules.
- **D-7** Each order is sized alone, from its own stop distance and the account when it is placed, with no cap on the total open risk (founder, 2026-12-18; README 9.4). Why: the source trades 1 lot per order with no cap; `peak_open_risk_usd` shows the total. Rejected: a total-risk cap — not in the method, and a strategy part no other type needs yet.

## 11. Open questions

_None._
