# ATR Zone E50 (`atr_zone_e50`)

The founder's second strategy, a second B1.32 reference type. It keeps the E50 idea of `margin_zone_e50`, but builds zones from the H4 ATR instead of CME margins, signals on H1 closes and enters with a limit order. Source: the founder's files in `source/`, received 2026-12-16; the founder calls it "E50 H1 SHORT-only v2 — MZ50 / SL70". Revision 2, "E50 Gold — Variant D", received 2026-12-17: the same method with no position limit and an optional filter of early anchor updates (1.7). Revision 3, "E50 MZ75 / 24H", files dated 2026-12-18, received 2026-12-20: Variant D with a longer take profit, MZ75, and a 24-hour timer from the first touch of MZ50 (1.8).

## 1. Method in brief

- **1.1** Zones: an ATR ZigZag on H4 gives a provisional swing extremum, the anchor `A`. The zone lies `2.0 × ATR` to `2.5 × ATR` from it: below a high (a SHORT zone), above a low (a LONG zone).
- **1.2** E50: the level halfway from the anchor to the zone's midpoint `MZ50`.
- **1.3** Signal: two consecutive H1 closes cross E50 toward the zone.
- **1.4** Entry: a limit order at E50 (a pullback). It is cancelled if price reaches `MZ0` first or a new zone version appears.
- **1.5** Exit: take profit at `MZ50` (v2) or `MZ0` (v1); stop loss at a fraction of the entry-to-`MZ100` distance beyond the entry (70 % in v2, 100 % in v1). No early exit.
- **1.6** The source trades SHORT only, on XAUUSD; long trades mirror it (7.6).
- **1.7** Revision 2, Variant D: every signal places its own limit, and each fill is its own position with its own stops, so several positions can be open at once (up to 9 in the reference). An optional filter skips signals on the first four anchor updates of a rising H4 swing. The zones, the signal, the entry and the exits of revision 1 are unchanged (3.27–3.34).
- **1.8** Revision 3, MZ75 / 24 h: Variant D, with and without the filter, with one exit change. A position no longer takes profit at `MZ50`: the first touch of `MZ50` starts a 24-hour timer, and the position closes at `MZ75` (three quarters of the way from `MZ0` to `MZ100`), at its unchanged stop loss, or at market when the timer runs out. Signals, orders and entries are those of revision 2 (3.35–3.43).

## 2. Source files

All in `source/E50_H1_MZ50_SL70_v2/` unless named otherwise. The Python files are the founder's own tester, not related to this repo's code; they are the exact definition where the rules text is silent.

| File | What | Language |
|---|---|---|
| `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_RULES.md` | Rules of v2, the changes from v1, geometry, the reference figures | Russian; [English](source/eng/E50_H1_MZ50_SL70_v2/E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_RULES.md) |
| `CHECKLIST_E50_H1_SHORT_ONLY_v2_MZ50_SL70.md` | How to run the source tester, the expected figures, version rules, next research checks | Russian; [English](source/eng/E50_H1_MZ50_SL70_v2/CHECKLIST_E50_H1_SHORT_ONLY_v2_MZ50_SL70.md) |
| `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py` | The strategy: H1 bars, zones, signal, pending order, M1 execution, statistics | Python |
| `e50_atr_backtest.py` | Data loading, spread, Wilder ATR, the ATR ZigZag (`candidate_events`) | Python |
| `app.py`, `requirements.txt`, `ЗАПУСК_ТЕСТЕРА.bat`, `ИНСТРУКЦИЯ_ТЕСТЕР.txt` | A Streamlit tester that runs the strategy with changed parameters; not part of the method | Python, Russian; [English instruction](source/eng/E50_H1_MZ50_SL70_v2/ИНСТРУКЦИЯ_ТЕСТЕР.txt) |
| `README.txt`, `FINAL_VERSION_MANIFEST.txt` | Package contents, baseline figures, the assumptions (contract size, no commission or swap) | English |
| `XAUUSDb_M1_20260102_20261214_backtester.csv`, `XAUUSDb_M1_202612150101_202612152358.csv` | Input M1 bid bars with spread in points, 2026-01-02 – 2026-12-15, the founder's broker | CSV |
| `XAUUSDb_H4_20260102_20261215_backtester.csv` | Input H4 bars of the same broker | CSV |
| `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_*.csv`, `REFERENCE_v2_*.csv` | Reference outputs: trades, signals, orders, monthly, summary | CSV |
| `*.png` | Screenshots of the founder's folders; no content | — |
| `source/note.txt` | List of the package's main files | Russian; [English](source/eng/note.txt) |

- **2.1** v1 (`E50_H1_SHORT_ONLY_EXPERIMENTAL_v1`) is not in the package. It is known only from RULES §3: v2 with TP `MZ0` and SL `2 × Entry − MZ100`.
- **2.2** Where the RULES text and the Python code differ in detail, the code wins: it produced the reference figures.
- **2.3** Prices are XAUUSD prices; a "price unit" is 1.00 USD of price, 100 points at 2 digits.

Revision 2, all in `source/E50_GOLD_VARIANT_D_BROWSER/`:

| File | What | Language |
|---|---|---|
| `docs/RULES_E50_GOLD_VARIANT_D.md` | Rules of Variant D: geometry, order lifecycle, no position limit, the anchor-update filter, what is left out, metrics | Russian; [English](source/eng/E50_GOLD_VARIANT_D_BROWSER/docs/RULES_E50_GOLD_VARIANT_D.md) |
| `docs/RESEARCH_DECISIONS_RU.md` | The founder's results and conclusions: D, D with the filter, a holdout check, other experiments | Russian; [English](source/eng/E50_GOLD_VARIANT_D_BROWSER/docs/RESEARCH_DECISIONS_RU.md) |
| `docs/SOURCE_PROVENANCE_RU.md`, `MANIFEST.sha256` | Where the files come from; SHA-256 of every file | Russian; [English](source/eng/E50_GOLD_VARIANT_D_BROWSER/docs/SOURCE_PROVENANCE_RU.md) |
| `e50_gold_variant_d.py` | The strategy: Variant D's replay, the anchor-update numbers, the new metrics | Python |
| `e50_atr_backtest.py`, `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py`, `XAUUSDb_*.csv` | Revision 1's code and data, imported by `e50_gold_variant_d.py` | Python, CSV |
| `app.py`, `requirements.txt`, `ЗАПУСК_ТЕСТЕРА.bat`, `README_RU.md` | A Streamlit tester that runs D with and without the filter and writes the counterfactual of 3.33; not part of the method | Python, Russian; [English README](source/eng/E50_GOLD_VARIANT_D_BROWSER/README_RU.md) |
| `runs/D_baseline_*.csv`, `runs/D_no_first4_*.csv` | Reference outputs: trades, signals, orders, summary | CSV |
| `runs/validation_reference/` | The same outputs again, plus `first4_blocked_signal_counterfactual.csv` and `validation_totals.json` | CSV, JSON |

- **2.4** Revision 2 does not change revision 1: its copies of revision 1's code and data are byte-identical to `source/E50_H1_MZ50_SL70_v2/` (checked, and every file matches `MANIFEST.sha256`). `runs/` and `runs/validation_reference/` hold equal CSVs.
- **2.5** Where the RULES text and `e50_gold_variant_d.py` differ in detail, the code wins, as in 2.2.
- **2.6** The figures of `RESEARCH_DECISIONS_RU.md` on the holdout, partial close with break-even, a limit of 2 positions ("variant B") and the loss pattern come from the founder's experiments EXP_001–EXP_005, whose code is not in the package. Only D and D without updates 1–4 can be reproduced (3.32).

Revision 3, in `source/E50_MZ75_24H/`: two near-identical tester folders, `D1_NO_FILTER` (D) and `D2_ANCHOR_1_4` (D without updates 1–4). Each holds:

| File | What | Language |
|---|---|---|
| `README_RU.md` | The rules of the folder's variant, its data and the model's limits | Russian; English: [D1](source/eng/E50_MZ75_24H/D1_NO_FILTER/README_RU.md), [D2](source/eng/E50_MZ75_24H/D2_ANCHOR_1_4/README_RU.md) |
| `README_FIXES_RU.md` | What the founder fixed in the testers, the re-run figures, open points | Russian; [English](source/eng/E50_MZ75_24H/D1_NO_FILTER/README_FIXES_RU.md) |
| `e50_mz75_24h_engine.py` | The strategy: Variant D's signals and orders with the MZ75 / 24 h exit, the new measures; the founder's experiment "E50_EXP_005 experiment 1" | Python |
| `e50_gold_variant_d.py`, `e50_atr_backtest.py`, `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py`, `XAUUSDb_*.csv` | Revisions 1 and 2's code and data, imported by the engine | Python, CSV |
| `run_tester.py`, `app.py`, `START_TESTER.bat`, `requirements.txt`, `.streamlit/config.toml` | A Streamlit tester: runs the folder's variant, a per-trade M1 chart with the timer, tables; not part of the method | Python |
| `runs/D1_no_filter_*.csv`, `runs/D2_anchor_1_4_*.csv` | Reference outputs: trades, signals, orders, summary | CSV |

- **2.7** Revision 3 changes no earlier file: its copies of revisions 1 and 2's code and data are byte-identical to `source/E50_GOLD_VARIANT_D_BROWSER/`, and its signals and orders CSVs are byte-identical to revision 2's `runs/D_baseline_*` and `runs/D_no_first4_*` (checked 2026-12-20). The two folders differ only in `run_tester.py` (`FILTER_ENABLED`), the README's title and mode line, and the theme colour.
- **2.8** Where `README_RU.md` and `e50_mz75_24h_engine.py` differ in detail, the code wins, as in 2.2.
- **2.9** The package came as `docs/strategies/1/`; it was moved here unchanged.

## 3. Method in detail

Times are the founder's broker server time, as in the CSVs. Item numbers are referred to from 6 and 7.

### ATR

- **3.1** ATR of H4 bars, period 14, Wilder smoothing as the source computes it: the true range `TR = max(high − low, |high − previous close|, |low − previous close|)`, the first bar's `TR = high − low`; `ATR₀ = TR₀`, `ATRᵢ = ATRᵢ₋₁ + (TRᵢ − ATRᵢ₋₁) / 14`; a value is reported from the 14th bar (index 13) on. It starts at the first H4 bar of the data, so values depend on where the data starts (pandas `ewm(alpha=1/14, adjust=False, min_periods=14)`). This is not the shared MT5 ATR (`B1-shared-parts` AC-2), a simple mean.

### ATR ZigZag

- **3.2** Inputs: the H4 bars, their ATR (3.1) and `zz_mult = 2.0` (v2; the function's default 1.5 is not used).
- **3.3** It starts at the H4 bar of index 14 (the bar after the ATR's first value). That bar's close is the seed `S`; it gives no event. The seed never moves.
- **3.4** With no direction yet, at each later bar: if `close ≥ S + zz_mult × ATR` (this bar's ATR), an up swing starts: the candidate is this bar's high. Else if `close ≤ S − zz_mult × ATR`, a down swing starts: the candidate is this bar's low.
- **3.5** In an up swing, at each bar: if `high > candidate`, the candidate becomes this high. Then, on the same bar, if `close ≤ candidate − zz_mult × ATR_c`, a down swing starts with this bar's low as the candidate. `ATR_c` is the ATR of the bar that set the current candidate. A down swing mirrors this (`low < candidate`; `close ≥ candidate + zz_mult × ATR_c`).
- **3.6** Each new candidate (3.4, 3.5) is a new zone version, numbered from 1: a SHORT zone from a high candidate, a LONG zone from a low one, with `A` the candidate and `ATR_c` its ATR. One bar can make two versions (a new high, then a reversal); the later one is active.
- **3.7** A version becomes known at its H4 bar's close (open + 4 h).

### Zone

- **3.8** For a SHORT zone: `MZ0 = A − near × ATR_c`, `MZ100 = A − far × ATR_c`, with `near = 2.0`, `far = 2.5`. A LONG zone mirrors it (`+`).
- **3.9** `MZ50 = (MZ0 + MZ100) / 2`; `E50 = (A + MZ50) / 2`, that is `A ∓ 1.125 × ATR_c`.
- **3.10** A new version replaces the active zone, whatever its direction; it resets the crossing baseline (3.13) and cancels a pending order (3.17). An open position keeps its stops.

### H1 bars and signal

- **3.11** H1 bars are built from M1 bid bars by clock hour of server time, including hours with fewer than 60 M1 bars; an hour with no M1 bar makes no bar. An H1 close is known at its bar's open + 1 h.
- **3.12** Only H1 closes known strictly after the active version became known count. At an equal time the zone comes first, so the H1 bar closing at the zone's own time is skipped.
- **3.13** The baseline is the last counted H1 close of the active version. A SHORT signal comes when the baseline is strictly above E50 and the new close strictly below it. Gaps between H1 bars (weekends, missing hours) do not break the pair. A close exactly at E50 is no cross; it becomes the baseline.
- **3.14** After a signal, whatever its outcome, the baseline is cleared: the next counted close starts a new pair.
- **3.15** A signal's outcome: `blocked_open_position` while a position is open; `blocked_existing_pending` while an order is pending; `no_execution_data` when no M1 bar follows; otherwise `limit_placed`. The source trades SHORT zones only; LONG zones make no signal.

### Pending order

- **3.16** A SHORT limit at E50, live from the first M1 bar that opens at or after the signal time. It has no expiry.
- **3.17** At each M1 bar (bid prices): if `high ≥ E50` and `low ≤ MZ0` both, it is cancelled as ambiguous; if only `low ≤ MZ0`, it is cancelled (`cancelled_MZ0_before_fill`); if only `high ≥ E50`, it fills at `max(open, E50) − slippage`. A new zone version cancels it (`cancelled_new_zone_version`). An order still pending when the data ends is dropped without a record.
- **3.18** One position or one pending order at a time.

### Exits

- **3.19** At the fill: `TP = MZ50` (v2) or `MZ0` (v1), from the zone of the order; `SL = entry + sl_fraction × (entry − MZ100)` with `sl_fraction` 0.70 (v2) or 1.0 (v1, the same as `2 × entry − MZ100`). If not `SL > entry > TP`, the trade is dropped (`invalid_after_fill`; never seen).
- **3.20** Checked on ask prices (bid + the bar's spread), from the fill's own M1 bar: `ask high ≥ SL` closes at `max(ask open, SL) + slippage` (SL wins when both are reached in one bar); else `ask low ≤ TP` closes at `min(ask open, TP) + slippage`.
- **3.21** No other exit: no early exit, time stop, break-even or partial close (the manifest says the 30 %/50 % break-even and partial-close experiments are not part of the baseline). At the end of the data a position closes at the last ask close + slippage (`END_OF_DATA`).

### Execution and money

- **3.22** Spread: each M1 bar's `spread_points × 0.01`, added to all of the bar's bid prices. Slippage: 0.05 price units against the account on every fill, the limit entry and the take profit included. No commission or swap.
- **3.23** P&L in price units `entry − exit` (short); USD = × `CONTRACT_OZ = 100`, an unverified contract size, so 1 lot of 100 oz. The founder reads the price-unit figures as the main ones.

### Records and reference figures

- **3.24** The source writes signals (time, zone version, previous and current H1 close, E50, MZ0, MZ100, anchor, ATR, outcome), orders (lifecycle and status), trades (entry, exit, TP, SL, zone values, reason, P&L, duration in M1 bars), a monthly table by entry month and a summary (net, gross wins and losses, profit factor, win rate, max closed-trade drawdown).
- **3.25** Reference, v2 on the included data (2026-01-02 – 2026-12-15, 5,661 H1 bars): 163 signals (83 `limit_placed`, 80 `blocked_open_position`); 83 orders (62 filled, 20 cancelled at MZ0, 1 by a new zone, none ambiguous); 62 trades, 40 TP and 22 SL; win rate 64.52 %; profit factor 2.0372; net 1,021.81 price units; max closed-trade drawdown −139.90. Two fills were at a better open than E50.
- **3.26** Geometry at an exact E50 entry: v2 reward 1.125 ATR, risk 0.9625 ATR, R/R ≈ 1.17; v1 reward 0.875 ATR, risk 1.375 ATR, R/R ≈ 0.64.

### Revision 2: Variant D

- **3.27** No position limit (replaces 3.18 and the blocked outcomes of 3.15): every signal places a SHORT limit at E50. Each order lives and is cancelled on its own by 3.16–3.17; each fill is its own position with its own entry, `TP` and `SL` (3.19), exited on its own by 3.20–3.21. The parameters are v2's (TP `MZ50`, SL fraction 0.70).
- **3.28** A new zone version cancels every pending order (3.10), so the pending orders always belong to the active zone and share its E50 and MZ0; open positions of earlier zones keep their stops. In effect D stacks entries within a zone.
- **3.29** The signals are revision 1's: D gives the same 163 signals at the same times with the same zone values (checked against revision 1's signals CSV). An order placed after the last M1 bar stays pending and is dropped; there is no `no_execution_data` outcome.
- **3.30** Anchor update number of a zone version: over the versions in order, a LONG version sets a counter to 0 and is numbered 0; a SHORT version adds 1 to the counter and takes its value. So the first high after the start or after a down swing is update 1, and each new high of the same up swing adds 1.
- **3.31** Filter, off by default: when on, a signal of a SHORT zone with update 1–4 places no order and is recorded as `blocked_first4_anchor`. The baseline clears as after any signal (3.14), so the filter changes no later signal. 96 of the 163 signals are on updates 1–4.
- **3.32** Reference, D on the included data, USD at 100 oz:

| Run | Orders | Trades | TP / SL | Win rate | PF | Net USD | Max closed DD | Max open positions | Peak open risk |
|---|---|---|---|---|---|---|---|---|---|
| D | 163 (121 filled, 41 cancelled at MZ0, 1 by a new zone) | 121 | 78 / 43 | 64.46 % | 1.9780 | 190,483.39 | −35,771.73 | 9 | 31,570.70 |
| D, no updates 1–4 | 67 (49 filled, 18 not) | 49 | 42 / 7 | 85.71 % | 7.8877 | 186,571.63 | −18,858.59 | 9 | 27,923.34 |

- **3.33** New measures: max open positions, the most positions open at once, counted on M1 bars from the entry bar to the exit bar; peak open risk, the largest sum over the positions open on one M1 bar of `(SL − entry) × 100` USD. The tester also writes a counterfactual: each blocked signal joined by signal time with D's trade, if any (72 of 96 would have filled: 36 TP, 36 SL, +3,911.76 USD).
- **3.34** Left out on purpose (RULES §7): partial close 30 % with break-even at 50 %, other break-even rules, blocking a zone's later signals after its first stop loss, any classifier of mixed market structure.

### Revision 3: MZ75 / 24 h

- **3.35** Signals, the anchor-update filter, orders, fills and stop losses are revision 2's (3.27–3.31), with v2's parameters (SL fraction 0.70). Only the take profit changes.
- **3.36** `MZ75 = MZ0 + 0.75 × (MZ100 − MZ0)`, for a SHORT zone `A − 2.375 × ATR_c`. At the fill, if not `SL > entry > MZ50 > MZ75`, the trade is dropped (`invalid_after_fill`).
- **3.37** Before the touch, at each M1 bar from the fill's own bar: `ask high ≥ SL` closes at the stop (3.20); else `ask low ≤ MZ50` is the first touch: the timer starts at that bar's time (its open), and if the same bar's `ask low ≤ MZ75` the position closes at `min(ask open, MZ75) + slippage` (`MZ75`).
- **3.38** After the touch, at each later M1 bar, in this order: `ask high ≥ SL` closes at the stop; `ask low ≤ MZ75` closes at `min(ask open, MZ75) + slippage` (`MZ75`); the first bar whose time is at least the touch time + 24 h closes at its ask close + slippage (`TIME_24H`). The 24 h are calendar time, weekends and gaps included.
- **3.39** Since `MZ75` lies beyond `MZ50`, price cannot reach `MZ75` without touching `MZ50` in the same bar or earlier. So the rule is the same as a take profit at `MZ75` from the fill plus a close at market 24 h after the first touch of `MZ50` (an observation, not the founder's wording).
- **3.40** No break-even, partial close or stop move. At the end of the data a position closes at the last ask close + slippage (`END_OF_DATA`).
- **3.41** Records: trades add `trade_no`, `mz50`, `mz75`, `extension_start_time` (the touch), `duration_min` (exit − entry, calendar minutes) and `extension_duration_min` (exit − touch); the summary counts exits by reason and adds two floating drawdowns. Both mark every open position to market on each M1 bar: "close" at the ask close, "M1 adverse" at the ask high; an exit bar's P&L counts as realized only. The adverse figure measures its peak on the adverse curve too, so it is not a bound on the close figure (D: −54,033 against −54,832).
- **3.42** Reference, revision 3 on the included data, USD at 100 oz; signals and orders as 3.32:

| Run | Trades | MZ75 / SL / TIME_24H | Win rate | PF | Net USD (price units) | Max closed DD | Max floating DD, close / M1 adverse | Max open positions | Peak open risk |
|---|---|---|---|---|---|---|---|---|---|
| D1, D with MZ75 / 24 h | 121 | 77 / 43 / 1 | 64.46 % | 2.1598 | 225,891.66 (2,258.92) | −34,297.85 | −54,832.34 / −54,033.34 | 9 | 31,570.70 |
| D2, D without updates 1–4, with MZ75 / 24 h | 49 | 42 / 7 / 0 | 85.71 % | 8.7655 | 210,349.06 (2,103.49) | −18,858.59 | −29,411.50 / −28,382.50 | 9 | 27,923.34 |

- **3.43** Against revision 2 (checked 2026-12-20, trade by trade on `order_id`): the same trades with the same entries and the same stop losses; of D's 78 take profits, 77 reached `MZ75` (a median 17 minutes after the touch, at most 1,409) and one closed on the timer (2026-04-09 21:56, +8.93 instead of +75.21 price units). No take profit of D became a stop loss. Net in price units +18.6 % for D1 and +12.7 % for D2.
- **3.44** The founder's open points (`README_FIXES_RU.md`): `Point = 0.01` for XAUUSDb is not checked against MT5; no commission or swap; a timer that runs out while the market is closed is not yet checked on a real case (by 3.38 it closes on the first bar after the reopen).

## 4. Variants

v1 and v2 are configs of this one type (1.4 of the strategies README), with the parameters of 7.7.

| Variant | TP | SL fraction | Direction | Positions | Filter |
|---|---|---|---|---|---|
| v1 | `MZ0` | 1.0 | short | 1 | off |
| v2 (baseline) | `MZ50` | 0.70 | short | 1 | off |
| v2 both **[P]** | `MZ50` | 0.70 | short and long | 1 | off |
| D (revision 2) | `MZ50` | 0.70 | short | no limit | off |
| D, no updates 1–4 (revision 2) | `MZ50` | 0.70 | short | no limit | updates 1–4 |
| D1, MZ75 / 24 h (revision 3) | `MZ75`, or market 24 h after the first `MZ50` touch | 0.70 | short | no limit | off |
| D2, no updates 1–4, MZ75 / 24 h (revision 3) | `MZ75`, or market 24 h after the first `MZ50` touch | 0.70 | short | no limit | updates 1–4 |

## 5. Inputs

- **5.1** H4 and H1 bars: built from cached M1 bars at broker server time (`B1-market-data` AC-2), the same rule as the source's (3.11). M1 bars carry the spread the source uses.
- **5.2** Instrument: the source uses `XAUUSDb` from the founder's broker; the backtester runs on `MetaQuotes-Demo` `XAUUSD`, so its figures will differ from 3.25 (7.5).
- **5.3** Contract size, volume and swaps come from `instrument_specs` (`B1-reference-data`), replacing `CONTRACT_OZ`.
- **5.4** No reference dataset is needed (no CME margins, no daily rollover), unlike `margin_zone_e50`.
- **5.5** The replay check of 7.5 reads the founder's CSVs in `source/`.
- **5.6** Revision 2 needs no new input: its data is revision 1's (2.4). Its replay reads `runs/validation_reference/`.
- **5.7** Account: the source has no balance or margin, so its positions are never refused. On the engine (`B1-costs-margin`) 9 one-lot XAUUSD positions at about 4,000 need about 36,000 USD margin at 1:100, within the default 100,000 USD balance; a refused fill would be recorded as `insufficient_margin`.
- **5.8** Revision 3 needs no new input: its data is revision 1's (2.7). Its replay reads `source/E50_MZ75_24H/*/runs/`.

## 6. Questions answered

The founder kept every **[P]** answer below, 2026-12-17.

- **6.1** The broker of `XAUUSDb` and its server time zone are not known. The replay check runs in the CSV files' own clock, treated as server time, with the H4 and H1 grouping of 3.11.
- **6.2** An M1 bar that reaches both E50 and MZ0: the source cancels the order (3.17). The shared simulated broker fills a limit inside the bar (`B1-execution` AC-11), and a strategy sees a bar only after the broker has processed it (AC-9), so the type cannot cancel it in time. The type keeps the trade and records a signal; matching the source would need a new engine order condition for a case that never happened in the reference data (0 of 83 orders).
- **6.3** Swaps: the source has none; the engine charges `instrument_specs` swaps. **[P]** Keep them; the difference shows as swap in the summary.
- **6.4** Sizing: the source trades 1 lot. **[P]** `risk` `fixed` 1.0 in the configs; `percent` and `money` through the shared sizing with E50 as entry and the 3.19 stop from E50.
- **6.5** Symbols: ATR zones need no per-symbol data. **[P]** Any symbol in `instrument_specs`; only XAUUSD configs are committed.
- **6.6** Long rules (7.6): the source never tested them. **[P]** The mirror of section 3: a LONG signal when the baseline is strictly below E50 and the close strictly above; a buy limit at E50; cancelled when the bid high reaches MZ0; TP and SL mirrored.
- **6.7** Chart elements (B1.34). **[P]** Levels `E50`, `MZ0`, `MZ50`, `MZ100`, the zone band between `MZ0` and `MZ100`, the anchor as a marker, and the ZigZag candidates as a line.
- **6.8** Later: the monthly table (3.24), the source tester's "full H1 only" switch, and the research checks of the checklist §F (sub-period and out-of-sample tests, MAE/MFE, spread and slippage sensitivity, stop diagnostics). Parameter overrides (B4.3) already cover the sensitivity runs.

## 7. Decisions taken

The founder, 2026-12-17, while this README was written. Where an item here differs from an earlier section, this one wins.

- **7.1** A new type, not a config of `margin_zone_e50` **[P]**: the zone width, the ZigZag, the signal timeframe and the entry order all differ, so it needs its own class (B1.13).
- **7.2** ATR: Wilder, exactly as 3.1, started from the run's first H4 bar, like the `margin_zone_e50` ZigZag works on the bars closed so far. A new shared indicator beside the MT5 ATR (BTS-1.44). A run from 2026-01-02 then gives the source's zones.
- **7.3** The ATR ZigZag of 3.2–3.7 becomes a shared indicator **[P]**.
- **7.4** Fills follow the engine (`B1-execution`, `B1-costs-margin`), not the source's 3.20 and 3.22: the limit carries SL and TP set from E50 when it is placed, so they act from the fill bar; `costs.spread_points` `"bar"`; `slippage_points` 5 on stop losses only; no take profit on the fill's own M1 bar; the engine's same-bar rule. Results differ from the source by cents per trade.
- **7.5** Reference check: a test replays the founder's CSVs (5.5) and must give the 163 signals of 3.25 with their times and zone values (version, anchor, ATR, E50, MZ0, MZ100) exactly. Trades are compared loosely, since fills follow 7.4.
- **7.6** Scope: v1 and v2 (section 4), with short and long trades; `direction` picks `short`, `long` or `both`, `short` by default as in the source.
- **7.7** Parameters **[P]**, defaults from v2: `atr_period` 14, `zz_mult` 2.0, `near_atr` 2.0, `far_atr` 2.5, `take_profit` (`mz0`, `mz50` or `mz100`; `mz50`), `sl_fraction` 0.70, `direction` `short`. Timeframes H4 (zones), H1 (signal) and M1 (orders).

## 8. Spec

- **8.1** One spec for B1.32 **[P]**: `docs/specs/backtester/B1-atr-zone-e50/`, covering the Wilder ATR, the ATR ZigZag, the type, its configs and the replay test.
- **8.2** Done: `B1-atr-zone-e50` covers v1, v2 and v2 both.
- **8.3** Revision 2: done, as two specs: `B1-independent-positions` (B1.39, the engine) and `B1-atr-zone-e50-variant-d` (the type's version 2, the filter, configs D, D without updates 1–4 and B, the replay). They answer section 9.
- **8.4** Revision 3 is not specified. **[P]** One spec, `docs/specs/backtester/B1-atr-zone-e50-mz75/` under B1.32: the type's version 3, its configs and the replay (section 10). No engine spec is needed (10.3). Next: the founder answers section 10, then the `spec-creator` interview.

## 9. Revision 2: open questions

Answered by the specs of 8.3; kept as asked.


- **9.1** [NEEDS CLARIFICATION] Positions. The engine holds one net position per run (`B1-execution` D-3, 3.7): a second fill in its direction joins it at the average price, and its stops replace the position's. D needs each fill to keep its own stops. **[P]** A new engine setting `max_positions` (1 by default, as today; a number; or none for no limit): each entry fill opens its own position with its own stops and its own trade record; an entry against an open position stays rejected; an entry beyond the limit is rejected and recorded. This changes `B1-execution` D-3.
- **9.2** [NEEDS CLARIFICATION] Configs. **[P]** `xauusd_d.json` (D) and `xauusd_d_no_first4.json`; variant B (2 positions, 2.6) is then only a parameter value, so `xauusd_b.json` too.
- **9.3** [NEEDS CLARIFICATION] Filter parameter. **[P]** `skip_anchor_updates`, an integer of at least 0, 0 (off) by default and 4 in `xauusd_d_no_first4.json`; long zones mirror it, counting LONG updates within a falling swing.
- **9.4** [NEEDS CLARIFICATION] Sizing with several positions. **[P]** Each order is sized alone by 6.4, from its own stop distance and the balance when it is placed; no cap on the total open risk, which 9.5 shows.
- **9.5** [NEEDS CLARIFICATION] Measures. **[P]** Max open positions and peak open risk (3.33) join the run summary, in the engine spec; the counterfactual of 3.33 is left for later, since two runs and their trade lists answer it.
- **9.6** [NEEDS CLARIFICATION] Replay. **[P]** As 7.5: D's 163 signals with their anchor update numbers, and the 96 blocked by the filter, exactly; trades loosely.
- **9.7** [NEEDS CLARIFICATION] Live runs. The MT5 demo account keeps each order as its own position, but the live runner treats the run's MT5 positions as one net position (`B3-live-runner` AC-17). **[P]** The engine spec covers live runs too: each simulated position maps to one MT5 position.
- **9.8** An M1 bar that reaches both E50 and MZ0 stays as 6.2: 0 of D's 163 orders were ambiguous.
- **9.9** Later: the holdout check, partial close with break-even, blocking a zone after its first stop loss (3.34), and the counterfactual report (9.5).

## 10. Revision 3: open questions

- **10.1** Type or config: revision 3 changes only the exit, so it is configs of this type, not a new type (1.4 of the strategies README). **[P]** The type's version 3, which adds the exit as parameters; with their defaults, v1, v2, D and B trade as before.
- **10.2** [NEEDS CLARIFICATION] Parameters. **[P]** `take_profit` gains `mz75`; a new `mz50_timer_hours` (number 0–720, default 0 = off, category `Exit`): above 0, a position whose price first reaches `MZ50` closes at market that many hours later. A config with `mz50_timer_hours` above 0 and `take_profit` `mz0` or `mz50` is refused, since the take profit comes first.
- **10.3** Engine: nothing new. Each position carries its own stop loss and take profit from the order (`B1-independent-positions`), and `close` names one position (its AC-9). The type now closes positions itself, which changes `B1-atr-zone-e50` AC-20 and `B1-atr-zone-e50-variant-d` AC-14 (5.4 notes).
- **10.4** [NEEDS CLARIFICATION] Timer clock. The shared time stop (`B1-shared-parts` AC-21) counts bars from the fill, skipping weekends; the source counts calendar hours from the touch. **[P]** The type's own rule in calendar time, as the source; a shared part only when a second type needs it.
- **10.5** [NEEDS CLARIFICATION] Touch price. **[P]** As the source: a short touches when the bar's ask low (bid low + the bar's spread) is at or below `MZ50`; a long when the bid high is at or above it. The touch bar may be the fill's own bar.
- **10.6** [NEEDS CLARIFICATION] Timer exit. A strategy sees a bar only after the broker has processed it, so the close fills at the next M1 bar's open with slippage, not at the expiry bar's ask close; like 7.4, a cents-level difference. **[P]** Accept it. The trade's exit reason is `signal`, with a signal `timer: 24 h after MZ50`; a signal `MZ50 touched` records the start.
- **10.7** [NEEDS CLARIFICATION] Floating drawdown (3.41). Our metrics hold the closed-trade drawdown only (`B1-run-store` D-6), and intrabar equity is `B5.6`. **[P]** Later, with `B5.6`; the replay compares closed-trade figures only.
- **10.8** [NEEDS CLARIFICATION] Chart. **[P]** Add the level `MZ75`, and a marker at each touch whose text names the timer's end time. The founder's per-trade playback with a countdown is later (10.11).
- **10.9** [NEEDS CLARIFICATION] Configs. **[P]** `xauusd_d_mz75.json` (D1) and `xauusd_d_no_first4_mz75.json` (D2): the D configs with `take_profit` `mz75` and `mz50_timer_hours` 24.
- **10.10** [NEEDS CLARIFICATION] Replay. **[P]** Signals and orders as `B1-atr-zone-e50-variant-d` AC-17, AC-18 (the CSVs are identical, 2.7). Trades: at least 113 of 121 (D1) and 45 of 49 (D2) with the same entry time, exit time and reason (`MZ75` as `take_profit`, `SL` as `stop_loss`, `TIME_24H` as `signal` within one M1 bar), and the net in price units within 2 % of 2,258.92 and 2,103.49.
- **10.11** Later: the floating drawdowns (10.7), the per-trade playback with the timer, the monthly table by exit month, MZ75 / 24 h with a position limit (variant B) or with long trades (possible by config, not tuned).
