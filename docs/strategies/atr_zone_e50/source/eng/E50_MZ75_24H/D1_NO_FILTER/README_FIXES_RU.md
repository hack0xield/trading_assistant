# E50 MZ75 / 24H — fixed testers D1 and D2

The archive holds two independent folders:
- `D1_NO_FILTER` — SHORT without the Anchor 1–4 filter (blue theme in the original styling).
- `D2_ANCHOR_1_4` — SHORT with the Anchor 1–4 filter (green theme in the original styling).

## Launch
1. Unpack the archive into a separate folder.
2. Open the folder of the tester you need.
3. Run `START_TESTER.bat`.
4. The browser interface opens locally. The tester works on historical data and does not connect to MT5.

## What was fixed
- `duration_min` is now computed as the calendar difference `exit_time - entry_time`.
- `extension_duration_min` is computed as `exit_time - extension_start_time`.
- A `trade_no` column (sequence number 1..N) was added to the trades CSV.
- In the interface, playback is limited to the interval from entry to exit.
- The timer does not keep counting after the trade closes.
- Playback shows the actual timestamp of the chosen M1 candle.
- Chart thinning keeps the candles of the entry, the first touch of MZ50 and the exit.
- A marker of the chosen time was added to the chart.
- The chart is labelled Bid OHLC; a separate note explains that SHORT/SL/TP execution uses a synthetic Ask OHLC = Bid + spread.
- The Floating DD note now states the limits of the intraminute stress curve.

## Re-run check
Both testers were re-run on the full available M1/H4 data. The number of trades, the signals, the exit reasons, the entry/exit times and the P&L matched the earlier results.

D1: 121 trades; Net P&L $225,891.66; PF 2.1598; Max Closed DD -$34,297.85.
D2: 49 trades; Net P&L $210,349.06; PF 8.7655; Max Closed DD -$18,858.59.

Check of the new durations: 0 mismatches in D1 and D2.
Sequence numbers: no gaps in either log.

## Important
- The original Baseline and the first archives were not changed.
- Point=0.01 for XAUUSDb still needs checking against the symbol's actual specification in MT5.
- Commission and swap are not included in the results.
- Checking the timer on an example where the time actually runs out while the market is closed remains a separate task.
