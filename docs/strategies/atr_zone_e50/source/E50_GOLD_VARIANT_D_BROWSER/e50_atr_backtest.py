"""
Runtime support module for E50 H1 SHORT-only v2.
Contains the same M1 spread preparation, H4 data loading, ATR and
causal ZigZag candidate-event logic used by the supplied base module.

Put this file in the same folder as the three input CSV files:
1) XAUUSDb_M1_20260102_20261214_backtester.csv
2) XAUUSDb_M1_202612150101_202612152358.csv
3) XAUUSDb_H4_20260102_20261215_backtester.csv
"""
from pathlib import Path
import pandas as pd
import numpy as np

BASE = Path(__file__).resolve().parent

M1_PART1 = "XAUUSDb_M1_20260102_20261214_backtester.csv"
M1_PART2 = "XAUUSDb_M1_202612150101_202612152358.csv"
H4_FILE = "XAUUSDb_H4_20260102_20261215_backtester.csv"

def _read_m1_part1(path):
    df = pd.read_csv(path, parse_dates=["timestamp"])
    required = {"timestamp", "open", "high", "low", "close", "spread_points"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"M1 part 1: missing columns: {sorted(missing)}")
    return df[["timestamp", "open", "high", "low", "close", "spread_points"]]

def _read_m1_part2(path):
    # The 15 December export is tab-delimited MT5 format.
    df = pd.read_csv(path, sep="\t")
    expected = ["<DATE>", "<TIME>", "<OPEN>", "<HIGH>", "<LOW>", "<CLOSE>", "<SPREAD>"]
    missing = set(expected).difference(df.columns)
    if missing:
        raise ValueError(f"M1 part 2: missing columns: {sorted(missing)}")
    out = pd.DataFrame({
        "timestamp": pd.to_datetime(df["<DATE>"] + " " + df["<TIME>"], format="%Y.%m.%d %H:%M:%S"),
        "open": df["<OPEN>"],
        "high": df["<HIGH>"],
        "low": df["<LOW>"],
        "close": df["<CLOSE>"],
        "spread_points": df["<SPREAD>"],
    })
    return out

m1_path1 = BASE / M1_PART1
m1_path2 = BASE / M1_PART2
h4_path = BASE / H4_FILE
for required_path in (m1_path1, m1_path2, h4_path):
    if not required_path.exists():
        raise FileNotFoundError(
            f"Required input file not found: {required_path.name}. "
            "Put all three CSV files beside this Python script."
        )

M1 = pd.concat(
    [_read_m1_part1(m1_path1), _read_m1_part2(m1_path2)],
    ignore_index=True
)
M1 = M1.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
M1["spread"] = pd.to_numeric(M1["spread_points"], errors="coerce").fillna(0) * 0.01
for col in ["open", "high", "low", "close"]:
    M1[col] = pd.to_numeric(M1[col], errors="coerce")
    M1[f"ask_{col}"] = M1[col] + M1["spread"]

H4 = pd.read_csv(h4_path, parse_dates=["bar_open_time"])
required_h4 = {"bar_open_time", "open", "high", "low", "close"}
missing_h4 = required_h4.difference(H4.columns)
if missing_h4:
    raise ValueError(f"H4 file: missing columns: {sorted(missing_h4)}")
H4 = H4.sort_values("bar_open_time").reset_index(drop=True)



def atr_wilder(df, period=14):
    prev=df.close.shift(1)
    tr=pd.concat([df.high-df.low,(df.high-prev).abs(),(df.low-prev).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/period,adjust=False,min_periods=period).mean()


def candidate_events(h4, zz_mult=1.5, atr_period=14):
    """Causal provisional candidate updates. Candidate becomes tradable only after H4 close."""
    x=h4.copy().reset_index(drop=True)
    x['atr']=atr_wilder(x,atr_period)
    direction=0; seed=None; extreme=None; ext_atr=None; ext_time=None
    events=[]; version=0
    for i in range(atr_period,len(x)):
        r=x.iloc[i]; a=r.atr
        if not np.isfinite(a) or a<=0: continue
        t=pd.Timestamp(r.bar_open_time)+pd.Timedelta(hours=4)
        if direction==0:
            if seed is None: seed=float(r.close); continue
            if r.close >= seed+zz_mult*a:
                direction=1; extreme=float(r.high); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'SHORT',extreme,ext_atr))
            elif r.close <= seed-zz_mult*a:
                direction=-1; extreme=float(r.low); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'LONG',extreme,ext_atr))
            continue
        if direction==1:
            if r.high>extreme:
                extreme=float(r.high); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'SHORT',extreme,ext_atr))
            if r.close <= extreme-zz_mult*ext_atr:
                direction=-1; extreme=float(r.low); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'LONG',extreme,ext_atr))
        else:
            if r.low<extreme:
                extreme=float(r.low); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'LONG',extreme,ext_atr))
            if r.close >= extreme+zz_mult*ext_atr:
                direction=1; extreme=float(r.high); ext_atr=float(a); ext_time=t; version+=1
                events.append((t,version,'SHORT',extreme,ext_atr))
    return events
