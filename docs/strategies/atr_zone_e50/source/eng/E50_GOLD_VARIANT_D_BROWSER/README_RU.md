# E50 Gold — Variant D (Browser Tester)

A separate reproducible tester for XAUUSDb. The original `E50_BASELINE_2026.zip` and the v2 strategy files are not changed.

## What is included

- `app.py` — the Streamlit browser interface.
- `e50_gold_variant_d.py` — the independent replay engine of variant D.
- `e50_atr_backtest.py` and `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py` — the unchanged runtime modules of the base strategy.
- Three source XAUUSDb CSVs (M1 for 02.01–15.12.2026, H4 for 2026 up to 15.12).
- `docs/` — rules, research decisions and instructions.
- `runs/` — the reference CSVs of the two variants, produced by the validation run.

## Running on Windows

1. Unpack the whole archive into a separate folder, for example `D:\E50_GOLD_VARIANT_D_BROWSER`. Do not unpack it over the old tester and do not mix folders.
2. Make sure Python 3.10 or newer is installed and the `py` command is available.
3. Double-click `ЗАПУСК_ТЕСТЕРА.bat`.
4. On the first run `streamlit`, `pandas`, `numpy` are installed. This needs internet access.
5. After the start a Streamlit browser page opens (usually `http://localhost:8501`). If the browser did not open automatically, copy the address from the black window into the browser.
6. Press **"RUN BOTH RUNS"**. The tester runs D baseline and D with the Anchor 1–4 filter and saves the results to a separate folder `runs/run_...`.
7. Switch the displayed variant in the left panel. The CSVs can be viewed and downloaded from the tabs.

## Stopping

Close the black window in which Streamlit runs. This stops the tester's server. Do not delete the `runs` folder if you want to keep the run history.

## File safety

The tester writes only to its own `runs/` folder. The source CSVs and strategy modules are not overwritten. Each run gets a new folder with a timestamp.
