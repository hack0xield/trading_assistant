from pathlib import Path
import pandas as pd
from e50_mz75_24h_engine import run_mz75_24h
FILTER_ENABLED = False
VARIANT_NAME = 'D1 — SHORT без фильтра Anchor 1–4'
OUT = Path(__file__).resolve().parent / 'runs'
def run_and_save():
    OUT.mkdir(exist_ok=True)
    trades, signals, orders, stats = run_mz75_24h(exclude_first4=FILTER_ENABLED, hold_hours=24)
    tag = 'D2_anchor_1_4' if FILTER_ENABLED else 'D1_no_filter'
    trades.to_csv(OUT/f'{tag}_trades.csv',index=False)
    signals.to_csv(OUT/f'{tag}_signals.csv',index=False)
    orders.to_csv(OUT/f'{tag}_orders.csv',index=False)
    pd.DataFrame([stats]).to_csv(OUT/f'{tag}_summary.csv',index=False)
    return trades, signals, orders, stats
