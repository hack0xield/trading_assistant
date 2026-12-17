# Checklist for running and checking E50 H1 SHORT-only v2 (MZ50 / SL 70%)

## A. Package contents
One folder must hold:
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py`
- `e50_atr_backtest.py`
- `XAUUSDb_M1_20260102_20261214_backtester.csv`
- `XAUUSDb_M1_202612150101_202612152358.csv`
- `XAUUSDb_H4_20260102_20261215_backtester.csv`

## B. Install and run
1. Install Python 3.10+ (if already installed, do not reinstall).
2. Open a command prompt in the package folder.
3. Install the dependencies once:
   `py -m pip install pandas numpy`
4. Run:
   `py E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py`
5. Wait for the `STATS` line in the window. Do not close the window before the calculation ends.

## C. Expected result files
After a successful run, the same folder will hold:
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_trades.csv`
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_signals.csv`
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_orders.csv`
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_monthly.csv`
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_summary.csv`

## D. Control figures on the current data
With the same input CSVs and Python library versions, expect:
- Signals: 163
- Orders placed: 83
- Filled trades: 62
- Wins: 40
- Losses: 22
- TP: 40
- SL: 22
- Win Rate: 64.516%
- Profit Factor: 2.0372
- Net P&L: 1,021.8087 price units
- Closed-trade Max DD: −139.8980 price units

If the figures differ, do not change parameters at random. Save the error text and the input CSVs, then check the dates, time zone, spread and the set of files.

## E. Version safety rules
- Do not overwrite v1.
- Do not change `TP_MODE`, `SL_FRACTION`, `SLIPPAGE`, the ZigZag and ATR parameters without creating a new version.
- Save every new variant under its own name.
- Do not include commission and swap in this series of tests.
- Treat money P&L as approximate: `CONTRACT_OZ=100` is a model assumption, not a confirmed broker specification.

## F. Next queue of research checks
1. Check the robustness of v2 on time sub-samples and in a sequential out-of-sample test.
2. Check intra-trade MAE/MFE and equity drawdown on M1 Ask High/Low; note separately that OHLC does not reveal the order of movement inside a candle.
3. Check sensitivity to spread and slippage.
4. Run structural diagnostics of the 16 stops of the original v1 and compare them with the 22 stops of v2.
5. Test each proposed filter separately; keep v1 and v2 unchanged.
