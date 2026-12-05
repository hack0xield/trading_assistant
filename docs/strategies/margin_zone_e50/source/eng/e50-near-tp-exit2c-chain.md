# E50 → near margin zone: original stop and confirmed early exit

Version: 2026-09-05, revision 2. Identifier: `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C_CHAIN`.

Revision 2 addition: after each executed take profit, build the next zone from the E50 of the closed trade's original zone, in the same direction. Enter on a daily crossing of the new E50, or on a limit retest of it under the condition of section 14.

A self-contained specification for implementing a causally correct backtest. This version keeps the provisional ZigZag logic and entry on daily clearing closes, uses the near take profit, the original stop from the researched HTML backtest, and an early exit after two consecutive closes beyond the original E50 on the extremum's side.

## 1. Key decisions

| Element | Rule |
|---|---|
| Zone anchor | For a regular zone, the provisional ZigZag candidate; for a continuation after TP, the E50 of the closed trade's zone |
| Entry signal | A daily crossing of E50; continuation has an exception, the limit retest of section 14 |
| E50 | Half the distance from the anchor to the middle of the zone |
| Take profit | Near boundary `MZ0` |
| Original stop | `SL = 2 × actual_entry_price − origin_MZ100` |
| Early exit | Two consecutive daily closes after entry beyond the original E50 on the anchor's side |
| Reaction to a candidate update | `KEEP_OPEN`: the position and its stored levels do not change |
| Positions | At most one open position per instrument |
| Chain after take profit | New anchor = origin_E50 of the closed trade; direction and distances are inherited |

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

Equality with the level is neutral: such a point does not form a crossing and breaks the pair of strictly opposite closes. Crossings toward the anchor and intraday crossings do not by themselves create a daily entry signal. The continuation limit entry of section 14 is a separate, explicitly allowed exception that does not require a pair of daily closes.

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
- After any exit, reset the entry crossing baseline. A new entry on a daily signal requires two new consecutive closes after the exit, forming a new crossing in an active and not yet used zone version. The exception is a new continuation limit order under section 14, available only after it is actually placed.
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

For daily signals, store both daily points, their session_id, validity/continuity, zone_id, E50, signal time, entry/skip status. For a limit entry the daily points are nullable: store the placement condition, and the time and price of the order and of its execution under section 14.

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

| Run | Take profit | Stop | Early exit | Chain |
|---|---|---|---|---|
| A | MZ100 | 2E − origin_MZ100 | No | No |
| B | MZ0 | 2E − origin_MZ100 | No | No |
| C — control | MZ0 | 2E − origin_MZ100 | Two consecutive adverse closes | No |
| D — this version | MZ0 | 2E − origin_MZ100 | Two consecutive adverse closes | Yes, including the conditional limit entry |

All four are KEEP_OPEN with respect to the candidate. Each run fully reprocesses the event stream, position release and subsequent entries. Recalculating the exits of a fixed historical list of trades must not be presented as a full backtest. The main comparison of the addition is D against C.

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
13. After any exit there is no entry from the old signal or from the same event; a daily entry needs two new points, a limit entry needs a newly placed order and a later executable event.
14. OHLC ambiguity is flagged and handled conservatively; a gap is not filled fictitiously at the stop level.
15. The last incomplete ZigZag is not turned into a confirmed pivot; open trades and EXIT_PENDING at the end of data are shown explicitly.
16. The full runs C and D recalculate entry availability; results account for real costs and the chosen way of sizing volume.

## 14. Continuation: a new zone after each take profit

### 14.1. Creation and inheritance

Create a child zone only after the position is fully and actually closed with `exit_reason = take_profit`. A profitable early exit, SL or end-of-data do not start a continuation. Reprocessing the same exit does not create a duplicate. The rule applies to both regular and child trades, whatever the entry method.

```text
child.source = TP_CHAIN
child.anchor_price = closed_trade.origin_e50_price
child.direction = closed_trade.direction
child.dFMZ = abs(parent_zone.anchor_price - parent_zone.mz0)
child.dIMZ = abs(parent_zone.anchor_price - parent_zone.mz100)
child.known_time = time_when_parent_TP_fill_is_known
child.parent_trade_id = closed_trade.id
child.parent_zone_id = closed_trade.origin_zone_id
child.chain_depth = parent_zone.chain_depth + 1
```

A regular ZigZag zone has `source = ZIGZAG`, `chain_depth = 0`. The first child's TP creates depth=2, and so on. One root trade defines `chain_id`. Do not introduce an arbitrary chain length limit; a protective technical limit must end the run with a diagnostic, not silently change the strategy.

Use the formulas of section 3 with the new anchor. For SHORT build downward, for LONG upward. The new anchor is a price level, not an observed extremum: do not assign it a fictitious pivot or touch index. `origin_candidate_leg_id` is nullable for a child zone; store the link to the root ZigZag separately.

Distances are inherited from the immutable parent zone, as in the preliminary estimate, and not taken from a future or current new margin schedule. The chain keeps these distances; margin updates continue to change only regular ZigZag zones. This is an explicit assumption of this version, not a claim that exchange requirements do not change. Store the date of the distances' source; another mode needs a separate comparison run.

Only the new zone gets a new E50. The already closed parent trade and its history do not change. The child's TP is its MZ0; after the actual entry, the child's SL = `2 * child_entry_price - child.MZ100`. The early exit uses the child's E50, not the root/parent E50.

### 14.2. Choosing the entry method at creation

Let `P` be the current available market price, from the same price stream that defines the levels/daily signals, at the moment the zone is created; do not substitute a future close. Store the price and timestamp. With no quote, postpone the evaluation to the first available one and record the delay. E50 and MZ0 must be correctly ordered in the trade's direction.

| Position of P | SHORT | LONG | Action |
|---|---|---|---|
| Strictly between E50 and the near zone | MZ0 < P < E50 | E50 < P < MZ0 | Place a limit order at E50 |
| Exactly at E50 or on the anchor's side | P >= E50 | P <= E50 | Wait for the regular pair of daily closes |
| At MZ0 or further in the direction of movement | P <= MZ0 | P >= MZ0 | End the branch without entry: `chain_target_already_reached` |

This is a one-time choice when the child zone is created. In daily mode, a later intraday crossing does not switch it to limit mode automatically. If, when a daily entry is executed, the price is already beyond MZ0, skip this signal per section 5; do not count it as an executed take profit and do not create the next zone.

Daily mode: two new valid consecutive points strictly after the zone is created cross its E50 in the direction of the zone. Neither the close point of the parent trade nor earlier points belong to the pair.

### 14.3. Limit order on the retest

```text
SHORT -> SELL LIMIT at child.e50_price
LONG  -> BUY LIMIT at child.e50_price
entry_type = CHAIN_LIMIT_RETEST
```

This order enters on a return from the zone to the equator, keeping the trade's direction toward the zone. No extra daily confirmation is needed for execution. While the order is active, do not create a second entry on a daily signal of the same child zone.

Execution conditions follow a real bid/ask model: a BUY LIMIT is executable when ask <= limit, a SELL LIMIT when bid >= limit. A touch of mid is not enough when there is a spread. Execution must happen after placement; a previous touch or the same parent TP event must not be used. The execution price must be no worse than the limit, considering available liquidity and the existing model. After the fill, compute TP/SL from the actual price per section 6.

Check the geometry at placement and at fill. With invalid geometry, do not open the trade, record the reason and close the branch. If the price reaches MZ0 before the fill, cancel the order and the branch as `chain_target_reached_without_entry`; do not create the next zone, since there was no take profit of a trade.

If one OHLC bar after placement contains both a touch of E50 and of MZ0 but the order is unknown, flag `ambiguous_chain_order`: the main conservative scenario is that MZ0 was reached before the entry and the order is cancelled. The fill-first scenario may be shown separately for sensitivity. When the order of fill and SL is unknown, do not count the obviously favourable sequence; use lower-timeframe data or conservative execution with a flag. If the intrabar moment of the parent TP is unknown, the child is available only after that bar completes. Running the whole bar of the parent TP through the child retroactively is forbidden.

### 14.4. Lifetime and ZigZag priority

For a reproducible implementation, adopt the following arbitration rules of this version. They replace the limit "until the next entry from the old list" used in the preliminary calculation with a causal rule on the live event stream.

1. One open position and at most one pending child zone/its limit order are allowed per instrument. A new child zone replaces the previous step only after that step's TP; no pyramiding.
2. The regular ZigZag keeps updating and collecting new daily crossings while the position is free and a child entry is pending. A candidate update by itself does not cancel the child or the order.
3. The first new allowed regular ZigZag signal while the position is free takes priority: cancel the pending child zone and order (`superseded_by_zigzag_signal`), then process the regular entry. Allowed means an active unused zone and a valid pair of closes per section 5. If the later execution of the regular entry is skipped because of a gap beyond TP, do not restore the cancelled chain.
4. If a child position is already open, regular signals are ignored until it exits. Do not close the child position for a regular entry and do not execute that missed signal later.
5. With simultaneous not yet executed regular and child signals, choose the regular one. An actual execution of an earlier placed limit order at a quote that precedes the receipt of the daily ZigZag signal takes priority by time. With an unresolvable timestamp tie, apply the order "earlier active limit → new daily signal" and record the source ambiguity.
6. After a child TP, create the next step. After a child SL, `e50_two_close_return` or end-of-data, end the chain. A positive P&L by itself does not mean TP.
7. With no new regular signal and no other reason for cancellation, the pending child zone stays active until the end of data; there is no fixed term in days. At the end of data, cancel the unexecuted order with `end_of_data_cancel`; do not create a fictitious trade.

Dates of future regular entries must not be used to cancel the chain. Check priorities and the number of positions in a full run, not by summing independent historical trade lists.

### 14.5. Chain example

```text
SHORT: parent anchor = 100, dFMZ = 10, dIMZ = 11
parent E50 = 94.75; parent TP = 90

After TP:
child anchor = 94.75
child MZ0 = 84.75; child MZ100 = 83.75
child MZ50 = 84.25; child E50 = 89.50
```

At P=90 the new E50 is still ahead of the price: wait for the daily crossing downward. With a known current P=89 after a TP with slippage, the price is between the new E50 and MZ0: place a SELL LIMIT at 89.50. With a fill at 89.50, get TP=84.75 and SL=95.25. After this TP executes, the next anchor = 89.50.

Mirror LONG: parent anchor=100, dFMZ=10, dIMZ=11, parent E50=105.25, TP=110. Child anchor=105.25, E50=110.50, MZ0=115.25, MZ100=116.25. At P=111 place a BUY LIMIT at 110.50; with a fill at that level, SL=104.75.

### 14.6. Additional records and comparison

Store `zone_source`, `chain_id`, `root_trade_id`, `parent_trade_id`, `parent_zone_id`, `chain_depth`, the inherited dFMZ/dIMZ and the date of their source, `creation_market_price/time`, `entry_mode`, the order's creation/activation/execution/cancellation, and the reasons for cancellation and ambiguity. Child trades store their own origin levels. Entry types: `ZIGZAG_DAILY_CROSS`, `CHAIN_DAILY_CROSS`, `CHAIN_LIMIT_RETEST`.

In the D vs C comparison, show separately the number and P&L of child trades, results by chain depth, the number of limit placements/fills/cancellations, the maximum chain length and the regular signals missed because of a child position. Break down the change in the total result into child trades and the change in the set of regular trades. An extra diagnostic run of D without limit mode is allowed, to isolate its effect.

The estimate "32 extra trades / +192.2 pips" is not a reference: it used proxy prices, a fixed original list and a window limited by the next original trade. In the full run, the number and the result may change.

### 14.7. Checks for the addition

1. After the TP of a regular or child trade, exactly one child is created from origin_E50, not from TP, exit_price or the current ZigZag.
2. Direction, dFMZ/dIMZ and ancestry are inherited; the child's levels are recalculated and immutable.
3. The child does not exist before the parent TP fill is known. With OHLC, the past part of the TP bar is not used.
4. After an SL/early/end-of-data exit, no child is created, even with a positive result.
5. The price position at creation unambiguously selects daily, limit or ended mode; equality is handled per the table.
6. SELL LIMIT and BUY LIMIT are mirrored, executed only after placement with a correct bid/ask check; there is no repeated daily entry at the same time as the limit.
7. MZ0 before the fill cancels the limit; an undefined OHLC order is flagged and does not turn into guaranteed profit.
8. After the fill, the child uses its own MZ0, its own MZ100 for SL and its own E50 for the two-day exit; the warning starts from CLEAR.
9. A new regular signal cancels the pending child per the priority; with an open child, the regular entry is skipped. Future entry dates are not used.
10. After a child TP, chain_depth increases by one; several positions cannot be opened and one limit cannot be executed twice.
11. The end of data cancels only the pending order; an open position is valued separately per section 9.
12. The total of D recalculates the whole stream, including displaced regular trades, costs and new entry moments, rather than adding +192.2 to the past result.
