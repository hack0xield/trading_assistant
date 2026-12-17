E50 H1 SHORT-only v2 — TP MZ50 / SL 70%

This is a separate experimental version. It does not overwrite v1.

Main changes:
- TP moved from MZ0 to MZ50.
- SL changed from 2*Entry - MZ100 to Entry + 0.70*(Entry - MZ100).
- Signal, zone construction, H1 crossing, pending-order cancellation and M1 execution logic remain as in v1.

Read:
1) CHECKLIST_E50_H1_SHORT_ONLY_v2_MZ50_SL70.md
2) E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_RULES.md

Input CSV files must be placed beside the Python files. Install dependencies with:
py -m pip install pandas numpy

Run:
py E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py
