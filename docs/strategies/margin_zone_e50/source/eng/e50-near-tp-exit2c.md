# E50 → near margin zone: original stop and confirmed early exit

Version: 2026-09-05. Identifier: `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C`.

A self-contained specification for implementing a causally correct backtest. This version keeps the provisional ZigZag logic and entry on daily clearing closes, uses the near take profit, the original stop from the researched HTML backtest, and an early exit after two consecutive closes beyond the original E50 on the extremum's side.

## 1. Key decisions

| Element | Rule |
|---|---|
| Zone anchor | The current provisional ZigZag candidate known at decision time |
| Entry signal | Two consecutive valid daily closes cross E50 toward the zone |
| E50 | Half the distance from the anchor to the middle of the zone |
| Take profit | Near boundary `MZ0` |
| Original stop | `SL = 2 × actual_entry_price − origin_MZ100` |
| Early exit | Two consecutive daily closes after entry beyond the original E50 on the anchor's side |
| Reaction to a candidate update | `KEEP_OPEN`: the position and its stored levels do not change |
| Positions | At most one open position per instrument |

"Original stop" means the actual formula from the researched backtest. It is NOT a stop at the extremum, NOT a stop halfway to the extremum and NOT a stop symmetric to the new near take profit. In this version, forced closing on a candidate update is disabled.

## 2. Data and reused components

Use without changes the existing `ZigZagTracker`, the FMZ/IMZ calculation, instrument data, the clearing/rollover calendar, the rules for validity and continuity of daily points, and the spread, commission and slippage model.

H4 is used for the ZigZag. Signals use only daily clearing/rollover closes, not an arbitrary H4 close or a calendar UTC close. Execution and the order of touches use the smallest available timeframe or ticks.

Normalise bar times explicitly: `bar_open_time`, `bar_close_time`. If the source timestamp marks the start of a bar, its close/high/low are available only once the bar is complete. The daily close must not be accidentally replaced by the close of the next H4 bar.

## 3. Zone geometry and E50

`dFMZ` is the distance to the near boundary; `dIMZ` to the far one. `0 < dFMZ < dIMZ` is required.

For a provisional high H:

```text
MZ0   = H - dFMZ
MZ100 = H - dIMZ
MZ50  = (MZ0 + MZ100) / 2
E50   = (H + MZ50) / 2
direction = SHORT
```

For a provisional low L:

```text
MZ0   = L + dFMZ
MZ100 = L + dIMZ
MZ50  = (MZ0 + MZ100) / 2
E50   = (L + MZ50) / 2
direction = LONG
```

In code: `mid_price = mz50_price = MZ50`; `e50_price = E50`. Entry and early exit use E50, not MZ50. MZ100 is needed for the original stop but is not the take profit of this version.

## 4. Causality and zone versions

1. `ZigZagTracker` processes only completed H4 bars. A candidate and its new version become known at the close of the corresponding H4 bar.
2. When looking for a high, use the current running high; when looking for a low, the running low. Do not trade before the ZigZag direction is established.
3. A strictly higher high or strictly lower low creates a new version of the candidate and the zone. An equal extremum may update the index, but not the level prices or the candidate's price version.
4. A change of FMZ/IMZ or other price inputs also creates a new immutable zone version.
5. A version is available for entry observations only strictly after `known_time`. Both crossing points must belong to the same version.
6. On a version change, reset the crossing baseline for new entries. Do not recalculate old versions retroactively.
7. Pivot confirmation is not required for entry. Candidates that did not become confirmed pivots, and their trades, remain in history.
8. A trade keeps its original version regardless of that version's later deactivation. A candidate update, pivot confirmation, a change of ZigZag direction and a change of margin distances do not change an open trade or its early-exit counter.

## 5. Entry

Observation object:

```text
DailyClose(session_id, time, price, valid, continuity_key)
```

Both closes must be valid, consecutive by the instrument's calendar and strictly after `zone.known_time`, with one active zone version. A missed expected session or an invalid observation breaks the pair. Weekends and holidays without an expected close are not gaps. Do not use a fixed 24/72-hour limit instead of the calendar.

```text
SHORT: previous_close > zone.e50_price AND current_close < zone.e50_price
LONG:  previous_close < zone.e50_price AND current_close > zone.e50_price
```

Equality with the level is neutral: such a point does not form a crossing and breaks the pair of strictly opposite closes. Crossings toward the anchor and intraday crossings do not by themselves create an entry.

`signal_time` is the moment the second close became known. Entry is executed at the first executable price after the signal is received; a single timestamp is allowed only when the order "signal known → execution" is provable. Do not fill the entry retroactively at E50 or at an already past close.

Skip the entry if the actual price has already reached or passed the near take profit:

```text
SHORT: entry_price <= origin_MZ0
LONG:  entry_price >= origin_MZ0
status = entry_beyond_target
```

In the signal model, record the difference between the signal time and the actual execution time. With invalid SL/TP geometry, skip the trade with the diagnostic `invalid_trade_geometry`.

## 6. TP, original SL and risk size

After the entry is executed, copy the original zone levels into the trade and compute:

```text
E  = actual_entry_price
TP = origin_MZ0
SL = 2 * E - origin_MZ100

initial_risk   = abs(E - SL)
initial_reward = abs(TP - E)
initial_RR    = initial_reward / initial_risk
```

For LONG, `SL < E < TP` must hold; for SHORT, `TP < E < SL`. Risk and potential profit are positive. With valid geometry, `initial_RR < 1`: the stop keeps the distance to the far boundary, while the take profit is closer. Do not restore 1:1 by moving the stop.

TP, SL, origin_E50, anchor and origin_MZ100 are immutable after entry. Prices are rounded by the existing tick-size policy; keep values before and after rounding for diagnostics.

Run the main comparison with the same fixed trade volume, as in the preliminary analysis. If an extra run with a fixed money risk is needed, mark it explicitly as separate and compute the volume from the distance to this SL. Do not silently change the position size together with the exit rule.

## 7. Early exit: two closes beyond E50

The check uses the E50 of the original trade, not of the current active zone:

```text
adverse(close):
    LONG  -> close.price < trade.origin_e50_price
    SHORT -> close.price > trade.origin_e50_price
```

States: `CLEAR`, `WARNING`, `EXIT_PENDING`. At entry: `CLEAR`. Count only daily closes with a time strictly after the actual entry. The entry signal point cannot be the first warning.

### Transitions

| State | New daily close | Action |
|---|---|---|
| CLEAR | Valid adverse | WARNING; store the first point |
| CLEAR | Equal to E50 or on the zone side | Stay CLEAR |
| WARNING | Next valid point by calendar is adverse | EXIT_PENDING; store the confirming point and send a market exit |
| WARNING | Next point on the zone side or exactly at E50 | Reset to CLEAR |
| CLEAR/WARNING | Invalid point or missed expected close | Reset to CLEAR |
| EXIT_PENDING | New prices/closes before execution | Do not cancel the confirmed exit |

If a gap is detected only when a new valid point arrives, first reset the old warning. The new adverse point may become the first warning of a new pair, but cannot confirm the old one.

One session is counted once. Duplicates do not increase the counter; conflicting duplicates are handled by the data quality rules. The condition is checked on closes: an intraday return to the zone side does not reset WARNING if the next daily close is adverse again.

### Execution

```text
exit_reason = e50_two_close_return
exit_signal_time = confirming_close.known_time
exit_price = first executable market price after signal is known
```

The logical decision is made on the second close. Executing retroactively at an already known close is forbidden. If the source contains only daily close prices, the estimate "fill = second_close.price" may be output only as a separate diagnostic scenario marked `close_price_proxy`, not as the main executable backtest. The main run needs quotes available after the signal, or the open of the next available bar with the cost model.

Do not wait for a third daily close to execute a confirmed exit. If the market is closed, execute at the first available quote after the open.

## 8. Priority of TP/SL and events

TP and SL are active at all times, including the first warning day and the next day before confirmation. If the position closed by TP/SL, remove WARNING/EXIT_PENDING and do not create a second exit.

Chronological order:

1. Execute previously available exits and process TP/SL touches in the actual order of quotes.
2. Complete the bar/session and make its data available. First account for TP/SL reached before or at this close.
3. For a trade still open, process the daily close and schedule a confirmed exit if needed.
4. For entries, process the daily point with the old known zone version. Forbid re-entry in the exit event and use of the same close as a new entry after the exit.
5. Update the ZigZag on the completed H4 and create new zones. They cannot be applied to this or an earlier close.
6. At the first following executable quote, execute the scheduled exit if the trade is still open.

If one quote simultaneously executes an active TP/SL and a scheduled market exit, process TP/SL first for deterministic classification; the existing model sets the execution price. With more precise data, use the provable order of events.

When the order of TP and SL touches inside an OHLC bar is unknown, the main scenario is SL first, with an ambiguity flag; TP first may additionally be output. Do not treat the high/low of a bar that started at the confirmation time as known before the decision. Account for gaps and slippage: a stop does not guarantee execution exactly at the level.

## 9. Position limits and re-entry

- At most one position per instrument; no averaging and no pyramiding.
- One zone version creates at most one trade.
- While a position is open, new entries are ignored, but market and zone updates continue.
- After any exit, reset the entry crossing baseline. A new entry requires two new consecutive closes after the exit, forming a new crossing in an active and not yet used zone version.
- Do not use crossings that happened during the previous trade for a retroactive entry.
- After the last available event, value the remaining position at the last executable price with reason `end_of_data`. If EXIT_PENDING has not yet been executed, store this fact separately; do not present it as an executed early exit.

## 10. Numeric examples

### SHORT

```text
H = 100; dFMZ = 10; dIMZ = 20
MZ0 = 90; MZ50 = 85; MZ100 = 80; E50 = 92.5
Daily closes 94 → 92: SHORT signal
Actual entry E = 92
TP = 90
SL = 2 * 92 - 80 = 104
Risk = 12; profit to TP = 2; RR = 1/6
```

After entry, closes 93 → 94 give a confirmed exit if TP/SL have not yet executed. With an executable price of 94.1 after the second close, the result before costs is `92 - 94.1 = -2.1`. Closes 93 → 92 cancel the warning. The sequence 93 → 92 → 94 → 95 confirms the exit only at 95.

This example deliberately shows that the original stop can lie even beyond the extremum: the formula must not be replaced by a stop at H.

### LONG

```text
L = 100; dFMZ = 10; dIMZ = 20
MZ0 = 110; MZ50 = 115; MZ100 = 120; E50 = 107.5
Daily closes 106 → 108: LONG signal
E = 108; TP = 110; SL = 96
```

After entry, closes 107 → 106 confirm the exit. Closes 107 → 107.5 reset the warning.

## 11. Records and reporting

Store the candidate/zone history: leg identifier, candidate and zone version, anchor, known_time, valid_from/invalidation, MZ0/MZ50/MZ100/E50, reason for the change. The eventual confirmation status is diagnostic only.

For signals, store both daily points, their session_id, validity/continuity, zone_id, E50, signal time, entry/skip status.

For each trade, store:

```text
trade_id, strategy_id, instrument, direction, size
origin_zone_id, origin_candidate_leg_id, origin_anchor_price
origin_e50_price, origin_mz0, origin_mz50, origin_mz100
entry_signal_time, entry_time, entry_price
initial_tp, initial_sl, initial_risk, initial_reward, initial_RR
exit_signal_time, exit_time, exit_price, exit_reason
gross_pnl_pips, gross_pnl_currency, commission, spread_cost, slippage, net_pnl
r_multiple, mae, mfe, bars_held
warning_count, warning_reset_count
confirmed_warning_time/price/session_id
confirming_close_time/price/session_id
pending_exit_at_end, ambiguous_tp_sl, execution_mode
```

Also keep a log of every WARNING/reset/confirmation with its reason, not only the last pair. Do not count the spread twice if it is already included in the execution bid/ask. Compute `r_multiple` from the initial risk to SL.

## 12. Comparison run

On the same data, costs and position rules, run:

| Run | Take profit | Stop | Early exit |
|---|---|---|---|
| A | MZ100 | 2E − origin_MZ100 | No |
| B | MZ0 | 2E − origin_MZ100 | No |
| C — this strategy | MZ0 | 2E − origin_MZ100 | Two consecutive adverse closes |

All three are KEEP_OPEN with respect to the candidate. Each run fully reprocesses the event stream, position release and subsequent entries. Recalculating the exits of a fixed historical list of trades must not be presented as a full backtest.

Metrics: number of signals/entries/skips by reason, TP/SL/early/end-of-data exits, win rate, average win and loss, gross/net P&L, profit factor, expectancy, average R, maximum drawdown, holding time, number of warnings and resets. Show results without end-of-data trades separately.

The preliminary HTML estimates (including −127.4 pips) are not an acceptance reference: they used fixed entries and proxy execution. Explain the difference from the full run through new entries, the calendar, execution prices and costs. After implementation, check separately on a held-out period without tuning parameters on it.

## 13. Mandatory checks

1. The formulas for E50, the near TP and the original SL match sections 3 and 6 for LONG/SHORT.
2. When TP changes from MZ100 to MZ0, the SL price does not change for the same entry and original zone.
3. A zone that became known at an H4 close does not form an entry from earlier events or from this same close.
4. An entry does not use points from different zone versions; equality does not create a crossing.
5. An entry price beyond MZ0 results in `entry_beyond_target`.
6. The first adverse close only creates WARNING; the second in a row confirms the exit.
7. A close on the zone side or exactly at E50 resets WARNING.
8. An intraday return without a corresponding daily close does not reset WARNING.
9. Weekends do not break adjacent trading sessions; a missed expected session, invalidity and a duplicate do not create a false confirmation.
10. A candidate update, pivot confirmation and a change of the active zone do not change origin_E50/TP/SL and do not reset the WARNING of an open trade.
11. TP/SL before the second close close the trade before the early exit; no double execution.
12. A confirmed exit is executed only after the confirmation is received; the future H4 high/low is not used before the bar completes.
13. After any exit there is no entry from the old signal or from the same event; two new points are needed.
14. OHLC ambiguity is flagged and handled conservatively; a gap is not filled fictitiously at the stop level.
15. The last incomplete ZigZag is not turned into a confirmed pivot; open trades and EXIT_PENDING at the end of data are shown explicitly.
16. The full run C recalculates entry availability; results account for real costs and the chosen way of sizing volume.
