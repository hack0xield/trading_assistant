# D2 — SHORT with the Anchor 1–4 filter

A standalone browser tester of E50 SHORT.

## Rules
- Entry: the original E50, with no change to the signal logic.
- SL: the original SL70, never moved.
- The first touch of MZ50 starts 24 hours of real elapsed time.
- Extension target: MZ75.
- If MZ75 is not reached within 24 hours, close at the Ask Close of the first available M1 candle after the time runs out.
- No BE and no partial take profit.
- On an SL/target conflict within one M1 candle, SL has priority.
- Mode: Anchor updates 1–4 are blocked.

## Launch
1. Unpack the folder.
2. Run `START_TESTER.bat`.
3. In the browser, press "RUN TEST" ("ЗАПУСТИТЬ ТЕСТ").

## Data
M1 history from 02.01.2026 to 15.12.2026 and H4, as used by the original Variant D.

## Model limitations
- 100 oz/lot; slippage 0.05.
- Commission and swap are not included.
- Execution is based on M1 OHLC; the order of prices within a minute is not known.
- Max Closed DD does not replace Floating DD.
- Positions open at the end of the history are closed on paper at the last Ask Close and marked END_OF_DATA.
- This tester does not connect to MT5 and does not open real or demo orders.


## Visual review and risk
- After a run, an M1 chart of the chosen trade is available with Entry, SL70, MZ50 and MZ75.
- Floating DD by Ask Close and a conservative M1 estimate by Ask High are shown separately.
- Max Closed DD and Floating DD are different measures.
- The M1 Ask High estimate does not replace a tick-level calculation of simultaneous extremes.
