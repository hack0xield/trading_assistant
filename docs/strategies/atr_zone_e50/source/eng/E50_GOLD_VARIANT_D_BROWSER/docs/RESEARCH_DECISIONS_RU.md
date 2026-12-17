# E50 Gold Variant D — decisions from the experiment results

Base sample period: 02.01.2026–15.12.2026, XAUUSDb. Model multiplier: 100 oz/lot. All results are a replay on historical OHLC data, not broker statements.

## Reference D with no position limit

- 163 signals; 163 orders; 121 filled trades; 42 unfilled/cancelled orders.
- TP 78; SL 43; WR 64.46%.
- PF 1.97797.
- Net P&L +$190,483.39.
- Max closed-trade DD −$35,771.73.
- Up to 9 positions at the same time.
- Peak modelled open risk $31,570.70.

Compared with the base mode of max 1 position: D's profit is higher, but its drawdown and exposure are higher too. So unlimited is a separate variant D, not a claim that it is better by every criterion.

## D excluding the first four Anchor updates

Full period:
- 163 signals classified; 96 blocked; 67 allowed.
- 49 trades filled: 42 TP, 7 SL; WR 85.71%.
- PF 7.88769.
- Net P&L +$186,571.63.
- Max closed-trade DD −$18,858.59.
- Peak modelled open risk $27,923.34.
- In the counterfactual baseline, 72 of the 96 blocked signals would have become trades: 36 TP and 36 SL; the total P&L of these 72 trades was +$3,911.76. That is, the filter removed an equal number of winning and losing trades and lowered D's total profit by $3,911.76.

Holdout check (signals 01.09–15.12.2026; no positions/orders carried over from the pre-holdout period):
- D baseline: 28 fills, 15 TP, 13 SL, net +$12,916.57, PF 1.2513, max DD −$27,633.75.
- D without Anchor 1–4: 7 fills, 7 TP, 0 SL, net +$27,864.48, max DD $0.
- Blocked signals: 21 would have become trades in the baseline (8 TP, 13 SL), their net −$14,947.91.

Interpretation: the holdout looks encouraging, but only 7 filled trades in the filtered group are not enough to confirm a stable edge. The filter is kept as a switchable experimental setting, not on by default.

## Other experiments

- Partial 30% + BE 50% on D: PF rose to 2.0667, WR to 78.51%, DD fell to −$21,307.81, but net P&L fell from +$190,483.39 to +$122,908.30. Not included.
- A position limit of 2 (variant B) showed PF 2.1823 and net +$168,535.14, with DD −$21,641.49 and max 2 positions. But the user's request is a separate version of exactly D, so the limit of 2 is not mixed into D.
- Loss Pattern Research: after the first SL in a zone, 20 SL and 3 TP followed in hindsight; the rule of blocking the zone's later signals has not passed a separate full check of all signals and remains a hypothesis.

## Reproducibility check

The new `e50_gold_variant_d.py` reproduced again:
- D baseline: 163 / 121 / 78 TP / 43 SL / PF 1.97797 / net $190,483.39.
- D no first four: 163 / 49 / 42 TP / 7 SL / PF 7.88769 / net $186,571.63.

The values match the archived results of EXP_001/EXP_005. The source files of the base strategy were not edited.
