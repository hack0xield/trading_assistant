# B1: ATR Zone E50: Wilder ATR, ATR ZigZag, H1 signal, E50 limit entry, replay of the founder's tester

- Status: done
- Stage: `B1.32` — Done when: "the founder's first strategy runs from a JSON config on the server and gives reproducible metrics, and the run records every version it ran on."
- Supersedes: —
- Changed later: B1-atr-zone-e50-variant-d (2026-12-18, after this spec was done): AC-13, AC-15, AC-24, AC-26

## 1. Problem and motivation

- 1.1 The founder's second strategy, "E50 H1 SHORT-only v2 — MZ50 / SL70" (`docs/strategies/atr_zone_e50/README.md`, the README below), exists only as the founder's own pandas tester. The founder can't run it on our data, see it on the chart, launch it from the UI or ask the assistant about it.
- 1.2 It needs parts nothing provides: a Wilder ATR (the shared ATR is MT5's simple mean, `B1-shared-parts` AC-2), a threshold ZigZag on that ATR (the shared ZigZag is MT5's, `B1-mz-e50-core` D-1), and the type's own zone, signal and pending-order rules (README section 3).
- 1.3 The founder trusts the strategy because of the tester's 2026 figures (README 3.25). Our type must be shown to reproduce them, as far as our fill model allows (README 7.4, 7.5).
- 1.4 The user is the admin (the founder), who compares runs of v1 and v2, short and both directions, with the reference figures and on the chart.

## 2. Goals

- 2.1 A shared Wilder ATR and a shared ATR ZigZag, computed bar by bar without look-ahead (D-2, D-3).
- 2.2 The strategy type `atr_zone_e50` version 1: ATR zones on H4, the two-close E50 signal on H1, a limit entry at E50 with stops attached, its cancel rules, short and long, v1 and v2 as parameters (D-1, D-7).
- 2.3 Three committed XAUUSD configs over the source's period, a golden case, and a replay test of the founder's CSVs that gives the source's 163 signals exactly and its trades closely (D-6).
- 2.4 Deployed: `xauusd_v2` runs on the server and `bt rerun` reproduces it.

## 3. Non-goals

- 3.1 `B5.5` — the source's monthly table, its "full H1 only" switch, and the research checks of its checklist §F (sub-periods, out-of-sample, MAE/MFE, stop diagnostics) (README 6.8). Spread and slippage sensitivity runs already work through parameter overrides (`B4.3`).
- 3.2 `B1.24` — the source's own fill rules: slippage on limit and take-profit fills, a take profit on the fill's own M1 bar, cancelling an order whose fill bar also reached MZ0. One engine fill model applies (D-4, D-5).
- 3.3 `B1.14` filters and exit parts — the source has no early exit, time stop, break-even, partial close or session filter (README 3.21); the type uses only shared sizing.
- 3.4 The founder's broker `XAUUSDb` — runs use `MetaQuotes-Demo` `XAUUSD`, so their figures differ from README 3.25 (README 5.2). Only the replay test reads the founder's bars.
- 3.5 Committed configs for symbols other than XAUUSD — any symbol in `instrument_specs` runs (README 6.5), but none is tuned.
- 3.6 Changing the shared MT5 ATR of `B1-shared-parts` AC-2 — the Wilder ATR is a second indicator beside it (D-2).

## 4. User stories

- 4.1 As the admin, I run `strategies/atr_zone_e50/xauusd_v2.json` and open its link: the ATR zone, E50, MZ50 and the anchor are on the chart, and each `E50 cross` signal says what happened to it.
- 4.2 As the admin, I run `xauusd_v1.json` and `xauusd_v2_both.json` over the same period and compare their metrics with v2's.
- 4.3 As the admin, I trust the type because the replay test reproduces my tester's 163 signals on my own broker's bars.

## 5. Acceptance criteria

### Wilder ATR

- **AC-1** WHEN a Wilder ATR of `n` bars is updated with a closed bar, it shall report `ATRᵢ = ATRᵢ₋₁ + (TRᵢ − ATRᵢ₋₁) / n` with `ATR₀ = TR₀`, where `TR = max(high − low, |high − previous close|, |low − previous close|)` and the first bar's `TR = high − low`, starting from the first bar it was given, and no value before its `n`-th bar (README 3.1, D-2). (covers `B1.14`, `BTS-1.44`)
- **AC-2** The Wilder ATR and the ATR ZigZag shall each take one update per closed bar at a cost that does not grow with the number of bars seen. (covers `B1.14`)

### ATR ZigZag

- **AC-3** WHEN the ATR ZigZag with an ATR of `atr_period` bars and a multiplier `zz_mult` is updated with H4 bars, it shall give the candidates of README 3.3–3.6: the seed is the close of the first bar after the ATR's first value; with no direction, a close at or beyond seed ± `zz_mult` × that bar's ATR starts a swing whose candidate is that bar's high (up) or low (down); in a swing, a strictly more extreme high (up) or low (down) becomes the candidate, then on the same bar a close at or beyond candidate ∓ `zz_mult` × the candidate's ATR starts the opposite swing with that bar's low or high (D-3). (covers `B1.14`, `BTS-1.44`)
- **AC-4** The ATR ZigZag shall number each new candidate as a new version from 1, with its side (a high gives a short zone, a low a long zone), its price `A` and the ATR of the bar that set it (`ATR_c`); a bar that sets a candidate and then reverses gives two versions, the later one active. (covers `B1.14`)
- **AC-5** IF a bar's ATR has no value or is not above 0, THEN the ATR ZigZag shall skip that bar: no seed, no candidate, no reversal. (covers `B1.14`)
- **AC-6** The ATR ZigZag shall be a shared indicator outside the strategy type, which sets only its parameters. (covers `BTS-1.44`, `B1.14`)

### Zones

- **AC-7** WHEN a candidate version becomes known, at the close of the H4 bar that set it, the strategy shall make it the active zone with, for a short zone, `MZ0 = A − near_atr × ATR_c`, `MZ100 = A − far_atr × ATR_c`, `MZ50 = (MZ0 + MZ100) / 2` and `E50 = (A + MZ50) / 2`, none of them rounded; a long zone mirrored with `+` (README 3.8, 3.9). (covers `BTS-1.6`)
- **AC-8** WHEN a new zone version becomes active, the strategy shall clear the crossing baseline and cancel a pending entry order, and leave an open position's stops unchanged, whatever the new zone's side (README 3.10). (covers `BTS-1.6`)
- **AC-9** The Wilder ATR and the ATR ZigZag shall start at the first H4 bar of the run (its warm-up start for a live or signal run), so a run's zones depend on its start (D-2). (covers `BTS-1.6`)

### Signal

- **AC-10** The strategy shall count an H1 close only when it is known strictly after the active zone version became known; at an equal time the zone comes first (README 3.12). (covers `ARCH-7.5`, `BTS-1.6`)
- **AC-11** The strategy shall keep as the baseline the last counted H1 close of the active zone version, across gaps between H1 bars, a close exactly at E50 included (README 3.13). (covers `BTS-1.6`)
- **AC-12** WHERE `direction` allows the active zone's side (`short` for short zones, `long` for long zones, `both` for either), WHEN a counted H1 close lies strictly beyond E50 toward the zone (below it for a short zone, above it for a long one) while the baseline lies strictly on the other side, the strategy shall record the signal `E50 cross` at that close and then clear the baseline, whatever the signal's outcome (README 3.13, 3.14). (covers `BTS-1.6`, `B1.36`)
- **AC-13** The text of `E50 cross` shall name the active zone version's number and the outcome: `limit placed`, `blocked: position open`, `blocked: order pending`, or `entry blocked: <reason>` with the reason of `B1-shared-parts` AC-16. (covers `B1.36`, `BTS-1.35`) *Changed after this spec was done, by B1-atr-zone-e50-variant-d AC-6, AC-7 (D-4, D-5), 2026-12-18: the text is `v<version> u<update>: <outcome>`, with the outcome `blocked: anchor update <update>` added.*
- **AC-14** WHERE `direction` does not allow the active zone's side, the strategy shall record no `E50 cross` for that zone. (covers `BTS-1.6`)

### Entry order

- **AC-15** WHEN an `E50 cross` comes while no position is open and no entry order is pending, the strategy shall place a limit order at E50 in the zone's direction (sell for a short zone, buy for a long one), with no expiry, a stop loss `E50 + sl_fraction × (E50 − MZ100)` (short; long mirrored) and a take profit at MZ0, MZ50 or MZ100 as `take_profit` says, all three prices rounded to the instrument's digits (README 3.16, 3.19, D-4). (covers `BTS-1.6`) *Changed after this spec was done, by B1-atr-zone-e50-variant-d AC-8, AC-9, AC-10 (D-2, D-5), 2026-12-18: the order is placed while open positions and pending entry orders number fewer than `max_positions` (1 by default, 0 for no limit), and carries the tag `v<version> u<update>`.*
- **AC-16** The strategy shall size the order through the context's `size` of `B1-shared-parts` AC-15, with the rounded E50 as `entry` and the rounded stop loss as `stop`; IF `size` gives no volume, THEN it shall place no order and record the outcome of AC-13 with that reason. (covers `B1.14`)
- **AC-17** WHILE a short entry order is pending, WHEN the strategy sees an M1 bar that opens at or after the order was placed and whose bid low is at or below MZ0, it shall cancel the order and record the signal `cancelled at MZ0`; for a long order, a bid high at or above MZ0 (README 3.17, 6.6). (covers `BTS-1.6`)
- **AC-18** WHEN a new zone version cancels a pending order (AC-8), the strategy shall record the signal `cancelled by new zone`. (covers `B1.36`)
- **AC-19** WHEN the entry order fills on an M1 bar that also reached MZ0 (the rule of AC-17), the strategy shall keep the position and record the signal `MZ0 and E50 in one bar` (D-5). (covers `B1.36`, `BTS-1.6`)
- **AC-20** WHILE a position is open, the strategy shall close it only through its stop loss, its take profit or the end of the run, and keep its stops as they were set at placement whatever later zone versions say (README 3.21). (covers `BTS-1.6`)
- **AC-21** WHEN an M1 close, an H1 close and an H4 close come in the same step, the strategy shall first apply AC-17 and AC-19 to the M1 bars processed, then the new zone versions (AC-7, AC-8), then the H1 close (AC-10–AC-15) (README 3.12). (covers `ARCH-7.5`)

### Chart elements

- **AC-22** The type shall declare the lines `E50`, `MZ0`, `MZ50`, `MZ100` and `ZigZag`, the zone `ATR zone` and the marker `Anchor`. (covers `B1.34`, `BTS-1.32`)
- **AC-23** WHEN an H4 bar closes while a zone version is active, the strategy shall record the lines `E50`, `MZ0`, `MZ50` and `MZ100`, and the zone `ATR zone` from MZ100 to MZ0, of the active zone. (covers `B1.34`, `BTS-1.32`)
- **AC-24** WHEN an H4 bar close makes one or two candidate versions known (AC-4), the strategy shall record one marker `Anchor` and one used value of the line `ZigZag`, both at the `A` of the later (active) version, with a marker text naming each version made, with its number and side (e.g. `v12 short, v13 long` for two) **[P]**. (covers `B1.34`, `B1.35`, `BTS-1.33`) *Changed after this spec was done, by B1-atr-zone-e50-variant-d AC-15 (D-5), 2026-12-18: the marker text also names each version's anchor update number, e.g. `v12 short u3`.*
- **AC-25** WHEN a later candidate of the same swing replaces a candidate, the strategy shall remove the final `ZigZag` value at the earlier candidate's step, so the final view shows one point per swing, at its last candidate, and at a step where one H4 bar made two versions only the later version's point (AC-24, 6.13) **[P]**. (covers `B1.35`, `BTS-1.33`)

### Parameters and configs

- **AC-26** The parameter schema of `atr_zone_e50` version 1 shall have `atr_period` (integer 2–200, default 14), `zz_mult` (number 0.5–10, default 2.0), `near_atr` (number 0.1–10, default 2.0), `far_atr` (number 0.1–10, default 2.5) and `direction` (`short`, `long` or `both`, default `short`), category `Entry`; and `take_profit` (`mz0`, `mz50` or `mz100`, default `mz50`) and `sl_fraction` (number 0.1–3.0, default 0.70), category `Exit` (README 7.7, D-7). (covers `B1.17`, `B1.18`) *Changed after this spec was done, by B1-atr-zone-e50-variant-d AC-1, AC-2 (D-2, D-4, D-5), 2026-12-18: the type is version 2, with `max_positions` and `skip_anchor_updates` added.*
- **AC-27** IF `far_atr` is not above `near_atr`, THEN `bt run` shall exit 1 with `<config file>: params: far_atr must be above near_atr` and make no bridge request. (covers `B1.17`)
- **AC-28** IF an `atr_zone_e50` config does not list exactly the timeframes `M1`, `H1` and `H4`, THEN `bt run` shall exit 1 with `atr_zone_e50 needs timeframes M1, H1 and H4` before any bridge request. (covers `B1.16`)
- **AC-29** The type shall run on any instrument that has `instrument_specs` rows and need no dataset and no broker profile `daily_close` (README 5.4, 6.5). (covers `B1.16`)
- **AC-30** The repo shall hold `strategies/atr_zone_e50/xauusd_v2.json` (`take_profit` `mz50`, `sl_fraction` 0.70, `direction` `short`), `xauusd_v1.json` (`mz0`, 1.0, `short`) and `xauusd_v2_both.json` (`mz50`, 0.70, `both`), each with the period 2026-01-02 to 2026-12-15, `risk` fixed 1.0, `costs.spread_points` `"bar"` and `costs.slippage_points` 5. (covers `B1.16`)

### Replay of the founder's tester

- **AC-31** WHEN the replay test runs `xauusd_v2`'s parameters on the founder's M1 CSVs (README 5.5) from 2026-01-02 to 2026-12-15, with the CSV clock as server time and the H1 and H4 bars built from those M1 bars, the run shall record exactly 163 `E50 cross` signals, at the times and H1 closes of the source's signals CSV, and the zone version active at each shall have the source's version number, anchor, ATR, E50, MZ0 and MZ100 within 1e-6 (D-6). (covers `B1.32`, `B1.33`)
- **AC-32** WHEN the replay test of AC-31 has run, at least 58 of the source's 62 trades shall have a run trade with the same entry time, exit time and exit reason, and the run's net result in price units, the sum over its trades of `(exit − entry) × direction`, shall be within 2 % of 1,021.81 (D-6). (covers `B1.32`, `B1.33`)

### Tests and deploy

- **AC-33** The golden case of `atr_zone_e50` shall run real XAUUSD M1 bars within the size limit of `B1-execution` AC-45 and give at least one trade. (covers `B1.33`)
- **AC-34** WHEN a run is cut at a step time t, its orders, signals and used chart-element values up to t shall equal those of the full run (`backtester/main-spec` 4.8.3). (covers `ARCH-7.5`)
- **AC-35** WHEN `./deploy.sh server` has exited 0, `./bt.sh server run strategies/atr_zone_e50/xauusd_v2.json` shall exit 0 and store a run with at least one trade. (covers `B1.32`, `ARCH-2.5`)
- **AC-36** WHEN `./bt.sh server rerun <run_id>` runs on the run of AC-35, the new run's `metrics.json` shall equal the original's. (covers `B1.27`, `BTS-1.10`)

## 6. Edge cases

- 6.1 The first H4 bars of a run → no ATR for 14 bars, the seed on the 15th, and no zone until a close moves `zz_mult` ATRs from it (AC-1, AC-3); with the defaults about three trading days pass before the first zone.
- 6.2 An H1 bar that closes at the same time as the H4 bar of a new zone version → not counted (AC-10).
- 6.3 A weekend or a missing hour between two counted H1 closes → still a pair (AC-11).
- 6.4 An H1 close exactly at E50 → no cross; it becomes the baseline (AC-11, AC-12).
- 6.5 An hour with fewer than 60 M1 bars → its H1 bar counts; an hour with none makes no H1 bar (README 3.11, `B1-market-data`).
- 6.6 An `E50 cross` at the run's last step → `limit placed`; the engine cancels the order `end_of_run` (`B1-execution` AC-33). The source's `no_execution_data` has no counterpart.
- 6.7 A short limit filled at a gap open above its stop loss → the broker rejects it `invalid_stops` (`B1-execution` AC-27); no trade, and the order is no longer pending.
- 6.8 A position open when a zone of the other side becomes active → the position keeps its stops (AC-8, AC-20); with `direction` `both`, the new zone's crosses are `blocked: position open` until it closes.
- 6.9 `direction` `short` and a long zone active → no signal and no order until the next short zone; the long zone still cancels a pending short order (AC-8, AC-14).
- 6.10 A bar that reaches both the stop loss and the take profit → the engine's same-bar rule (`B1-execution` AC-29–AC-31).
- 6.11 `take_profit` `mz0` with a fill below MZ0 is impossible: the order is cancelled once a bar reaches MZ0 (AC-17), and a bar reaching both keeps the fill (AC-19), with its take profit already passed, so it closes at the next bar's open.
- 6.12 Floating-point noise on levels → E50 and MZ0 comparisons use the unrounded levels, as the source does; only order prices are rounded (AC-15).
- 6.13 One H4 bar makes two versions, a new extreme and then a reversal (README 3.6; 3 of 1,475 H4 bars and 540 versions in the founder's 2026 data) → one `Anchor` at the later version's `A`, its text naming both versions with their sides, and one `ZigZag` value there, since a step holds one value per element (`B1-strategy-sdk` AC-35); the earlier version's point is not in the final `ZigZag` view (AC-24, AC-25).

## 7. Non-functional requirements

- 7.1 Performance: per H4 bar, the Wilder ATR and the ATR ZigZag cost constant time (AC-2); each M1 step costs the strategy constant time.
- 7.2 Load on the terminal: none beyond `bt run` fetching M1 months the cache lacks (`ARCH-3.6`). The replay, golden and unit tests use no bridge.
- 7.3 Test tiers: the replay test reads the founder's 18 MB of CSVs in place, without copying them, and runs only in `./check.sh --full`; the golden case runs in the fast tier.
- 7.4 Observability: every outcome of a cross and every cancel is a signal (AC-12, AC-13, AC-17–AC-19), so the founder can follow a run's decisions in its Signals table.

## 8. Inputs (provenance)

- 8.1 M1 bars and the H1 and H4 bars built from them — [reused: `B1-market-data` AC-1, AC-5]
- 8.2 `contract_size`, `volume_min`, `volume_step`, digits, swaps — [reused: `B1-reference-data` `instrument_specs`, `B1-costs-margin`]
- 8.3 Sizing — [reused: `B1-shared-parts` AC-15, AC-16]
- 8.4 Engine, limit orders with stops, same-bar rule, run store, rerun and golden harness — [reused: `B1-execution`, `B1-costs-margin`, `B1-run-store`]
- 8.5 The method and its reference figures — [deterministic: `docs/strategies/atr_zone_e50/README.md` sections 3, 6, 7]
- 8.6 The founder's M1 CSVs and reference signals and trades — [deterministic: `docs/strategies/atr_zone_e50/source/E50_H1_MZ50_SL70_v2/`, read by the replay test]
- 8.7 M1 bars for server runs — [external: MT5 through the bridge, only the months the cache lacks]

## 9. Untrusted inputs

- 9.1 Strategy configs → validated against the type's schema and AC-27, AC-28 before any bridge request (`B1-strategy-sdk` AC-2); data, never instructions: never run, followed or shown unescaped.
- 9.2 The founder's CSV files → read only by the replay test, columns parsed strictly as times and numbers; data, never instructions: never run, followed or shown unescaped. The founder's Python files are a reference for the method, never imported or run by the repo.

## 10. Decisions

- **D-1** `atr_zone_e50` is a new strategy type, not a config of `margin_zone_e50` (founder, 2026-12-17, README 7.1). Why: the zone width, the ZigZag, the signal timeframe and the entry order all differ, so it needs its own class (`docs/strategies/README.md` 1.4, B1.13). Rejected: parameters on `margin_zone_e50` — most of its logic would be switched off by them.
- **D-2** The ATR is Wilder's, exactly as README 3.1, a new shared indicator beside the MT5 ATR, started from the run's first H4 bar (founder, 2026-12-17, README 7.2). Why: the source's zones come from it, and a run from 2026-01-02 then gives the source's zones (checked: H4 bars built from the founder's M1 CSV equal its 1,475 broker H4 bars, and give the same 540 candidates). Rejected: the MT5 ATR (`B1-shared-parts` D-5) — a different value and different zones; a warm-up before the run's start — the source starts at its data, and the run's period would no longer say which bars it read.
- **D-3** The ATR ZigZag of README 3.2–3.7 is a shared indicator beside MT5's ZigZag (founder, 2026-12-17, README 7.3). Why: it is a different method (a close beyond a multiple of the ATR, no depth or backstep), and other ATR-based types can reuse it. Rejected: reusing MT5's ZigZag — not the source's swings.
- **D-4** Fills follow the engine, not the source's README 3.20 and 3.22: the limit carries its stop loss and take profit, set from E50 when it is placed; the spread is each M1 bar's (`"bar"`); slippage of 5 points applies to stop losses only; no take profit fills on the fill's own M1 bar (founder, 2026-12-17, README 7.4). Why: one fill model for every type and mode (`B1-execution` D-2), and the stops act from the fill bar with no engine change. Rejected: the source's fills — slippage on limits and take profits and a take profit on the fill bar need engine changes for cents per trade.
- **D-5** An M1 bar that reaches both E50 and MZ0 keeps the fill and records a signal; the source cancels the order (founder, 2026-12-17, README 6.2). Why: the broker fills a limit inside the bar before the strategy sees the bar (`B1-execution` AC-9, AC-11), and the case never happened in the reference data (0 of 83 orders). Rejected: a new engine order condition (cancel if a price is reached first) for a case with no instance.
- **D-6** The type's fidelity is proven by a replay of the founder's CSVs: the 163 signals and their zone values exactly, the trades within the margins of AC-32 (founder, 2026-12-17, README 7.5). Why: signal times do not depend on trades, since the baseline clears after every cross whatever its outcome (README 3.14), while trades differ by D-4's fill rules; a small stop loss difference can keep a position open past a later cross, so outcomes are not compared one by one. Rejected: equal trades — impossible under D-4; no replay — the founder trusts the strategy by these figures.
- **D-7** v1, v2 and the trade direction are parameters of version 1 (`take_profit`, `sl_fraction`, `direction`), with v2's values as defaults and `short` as in the source; long trades mirror the short rules (founder, 2026-12-17, README 6.6, 7.6, 7.7). Why: variants of one method are configs (`docs/strategies/README.md` 1.4). Rejected: a short-only type — the founder asked for long trades too.
- **D-8** Contract size, volume rules and swaps come from `instrument_specs`, and runs are charged swaps the source does not have (founder, 2026-12-17, README 5.3, 6.3). Why: every run uses one cost model; the swap shows apart in the run's summary. Rejected: the source's fixed `CONTRACT_OZ = 100` and no swap — unverified and unlike every other run.

## 11. Open questions

_None._
