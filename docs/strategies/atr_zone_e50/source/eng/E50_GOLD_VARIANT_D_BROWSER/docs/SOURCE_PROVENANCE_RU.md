# Sources and provenance of the package

The Variant D package is built from `E50_BASELINE_2026(1).zip`, provided in the project. The v2 runtime modules and the source XAUUSDb CSVs were copied from it without editing:

- `XAUUSDb_M1_20260102_20261214_backtester.csv`
- `XAUUSDb_M1_202612150101_202612152358.csv`
- `XAUUSDb_H4_20260102_20261215_backtester.csv`
- `e50_atr_backtest.py`
- `E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py`

The new code `e50_gold_variant_d.py` is a separate replay implementation for unlimited Variant D and the switchable Anchor updates 1–4 filter. It imports the base modules and uses the source CSVs as read-only inputs. The Streamlit interface and the new results are kept separately.

The validation run of the new module again matched the previously saved results of D and EXP_005. The SHA-256 of every file of this package is listed in `MANIFEST.sha256`.
