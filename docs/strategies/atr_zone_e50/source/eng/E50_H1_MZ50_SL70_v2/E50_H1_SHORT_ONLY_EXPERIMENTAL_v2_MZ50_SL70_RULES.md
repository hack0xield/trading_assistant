# E50 H1 SHORT-only — v2 (TP MZ50 / SL 70%)

## 1. Version status
This is a separate experimental version, v2. The original `E50_H1_SHORT_ONLY_EXPERIMENTAL_v1` is not changed.
The purpose of v2 is to test a more balanced Take Profit / Stop Loss geometry while keeping the previous logic of zone construction, the H1 signal and M1 execution.

## 2. What stayed unchanged
- Instrument: XAUUSDb.
- Direction: SHORT only.
- Zones are built from H4 ZigZag candidates with `zz_mult=2.0`, ATR period 14.
- For each zone version: `near = 2.0 × ATR`, `far = 2.5 × ATR`.
- `MZ0 = Anchor − 2.0 × ATR`.
- `MZ100 = Anchor − 2.5 × ATR`.
- `MZ50 = (MZ0 + MZ100) / 2`.
- `E50 = (Anchor + MZ50) / 2`.
- H1 is built from M1 on calendar hour boundaries.
- Signal: the previous completed H1 close is strictly above E50, the current completed H1 close is strictly below E50, and both candles belong to the same zone version.
- After the signal, a SHORT limit order is placed at E50.
- One open position or one pending order at a time.
- The pending order is cancelled when MZ0 is reached before the fill, on an ambiguous touch of E50 and MZ0 within one M1 candle, or when a new zone version appears.
- For SHORT, the entry is modelled on Bid; exits are checked on Ask.
- If SL and TP are both reached within one M1 candle, SL takes priority.
- Model slippage: 0.05 price units.
- Commission and swap are not included.

## 3. Changes v1 → v2

### v1
- `TP = MZ0`
- `SL = 2 × Entry − MZ100`
- Hence the `Entry–SL` distance equals 100% of the `Entry–MZ100` distance.

### v2
- `TP = MZ50`
- `SL = Entry + 0.70 × (Entry − MZ100)`

That is:
- Take Profit moved from MZ0 to MZ50.
- Stop Loss moved closer to Entry: its distance is 70% of the Entry–MZ100 distance.
- The signal, zone, entry and execution-modelling logic did not change.

## 4. Theoretical geometry for an entry exactly at E50

With `near=2 ATR` and `far=2.5 ATR`:
- `MZ0 = Anchor − 2.0 ATR`
- `MZ100 = Anchor − 2.5 ATR`
- `MZ50 = Anchor − 2.25 ATR`
- `E50 = Anchor − 1.125 ATR`

Hence:
- potential profit `Entry–TP = 1.125 ATR`;
- distance `Entry–MZ100 = 1.375 ATR`;
- distance `Entry–SL = 0.70 × 1.375 = 0.9625 ATR`;
- theoretical Reward/Risk ≈ `1.169 : 1`.

Actual distances may differ because of gaps / fill price, spread and slippage.

## 5. Re-test on the supplied data
Data period: 02.01.2026–15.12.2026.
- M1: 338,834 rows after merging the two files; last record 15.12.2026 23:58.
- H4: the user's file up to 15.12.2026.
- Trades: 62.
- TP: 40.
- SL: 22.
- Win Rate: 64.52%.
- Profit Factor: 2.0372.
- Net P&L: 1,021.8087 price units.
- Max drawdown on closed trades: −139.8980 price units.

The money equivalent in the code is computed nominally with `CONTRACT_OZ=100`. The broker's contract size is not confirmed, so the main metrics are price units, PF, Win Rate and drawdown. Commissions and swaps are not included; spread and model slippage are included.

## 6. Limits of interpretation
- The result is a historical test, not a guarantee of future returns.
- Max DD in the code's report is computed on closed trades. It is not intra-trade MAE/MFE or a tick equity drawdown.
- SL priority over TP within one M1 candle is a conservative rule.
- Execution inside an M1 candle is reconstructed from OHLC, not from the tick stream.
- Before use in further experiments, v2 must pass robustness checks and structural diagnostics of the stops.
