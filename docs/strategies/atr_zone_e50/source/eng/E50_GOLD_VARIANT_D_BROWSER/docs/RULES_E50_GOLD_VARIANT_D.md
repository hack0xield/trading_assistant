# E50 Gold rules — Variant D

## 1. Purpose

A separate test variant of E50 for XAUUSDb. It is a historical research replay, not an expert advisor for automatic trade execution.

## 2. Strategy layers

- H4: causal construction of ZigZag candidate zones.
- H1: forming the SHORT signal on the H1 close.
- M1: modelling the limit execution and the exit.
- Direction: SHORT only.

## 3. Geometry and parameters

- ATR: Wilder(14) on H4.
- ZigZag threshold: 2.0 × ATR.
- MZ0 = Anchor − 2.0 × ATR.
- MZ100 = Anchor − 2.5 × ATR.
- E50 = midpoint(Anchor, midpoint(MZ0, MZ100)).
- Entry: SHORT limit at E50 or better.
- TP: MZ50 = midpoint(MZ0, MZ100).
- SL: Entry + 0.70 × (Entry − MZ100).
- Slippage: 0.05 XAU price units on entry and exit.
- Model contract: 100 oz per 1 lot — only a calculation multiplier; the broker's specification is not confirmed.
- Spread: the source field `spread_points` × 0.01; ask OHLC is built from bid OHLC + spread.
- Commission and swap are not included.

## 4. Pending-order lifecycle

A pending order is cancelled:
- if MZ0 is reached before the fill;
- if E50 and MZ0 are both touched in one M1 candle (the unknown order inside the candle is treated conservatively as a cancel);
- when a new H4 zone version appears.

For SHORT, the entry is checked on bid High. Exits are checked on ask High/Low. If SL and TP are reached in one M1 candle, the code gives priority to SL.

## 5. Variant D — unlimited positions

There is no limit on the number of positions open at the same time. Each filled order has its own Entry, TP, SL and zone identifier. A new signal can be accepted even if other positions are already open.

## 6. Additional switch: exclude Anchor updates 1–4

Inside each rising H4 ZigZag leg, SHORT candidate updates are numbered in sequence. The first SHORT candidate after initialisation or a confirmed reversal is update 1. Each new H4 high increases the number. A confirmed switch to a falling leg resets the counter; the next SHORT candidate starts a new numbering.

When the switch is on, SHORT signals on updates 1, 2, 3 and 4 are blocked when the signal forms. From update 5 on, signals are allowed. This is a filter at the signal/order placement stage, not a change of the H4/H1 logic.

The filter is not on by default in the reference D. It is kept as a research option: the full period gave a slightly lower total profit, despite a higher PF and a smaller drawdown. The holdout segment looked better, but held only 7 filled trades.

## 7. What is deliberately not included

- Partial close 30% + BE 50%: not included, rejected by the user earlier; in D it lowered the total profit compared with D baseline.
- BE30, BE50 and PART30_BE*: not included as base position-management rules.
- "After the first SL, block the zone's other signals": only a candidate for separate research, not a confirmed rule.
- Any classifier of mixed/transition structure: not included until it is separately formalised and tested.
- There is no automatic trading and no sending of orders to a broker account.

## 8. Metrics and limits

Max DD is computed over the sequence of closed trades (closed-trade equity drawdown), not over floating equity. Peak open risk is the model sum of the stop risks of the positions open at the same time. M1 OHLC does not reveal the exact sequence of ticks inside a minute. All USD values are conditional at 100 oz/lot; the broker's contract size, commission and swap are not confirmed.
