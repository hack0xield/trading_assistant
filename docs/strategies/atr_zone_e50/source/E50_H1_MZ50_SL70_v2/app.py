from pathlib import Path
import json, shutil, subprocess, sys, zipfile, time
from datetime import datetime
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA = ROOT if (ROOT / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py").exists() else ROOT / "E50_H1_MZ50_SL70_v2"
RUNS = ROOT / "runs"
SETTINGS = ROOT / "settings.json"
RUNS.mkdir(exist_ok=True)

DEFAULTS = {
    "slippage": 0.05,
    "sl_fraction": 0.70,
    "zz_mult": 2.0,
    "atr_period": 14,
    "contract_oz": 100.0,
    "strict_full_h1": False
}

def load_settings():
    if SETTINGS.exists():
        try:
            d = json.loads(SETTINGS.read_text(encoding="utf-8"))
            return {**DEFAULTS, **d}
        except Exception:
            pass
    return DEFAULTS.copy()

def save_settings(d):
    SETTINGS.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

def make_run(params):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RUNS / f"run_{stamp}"
    work = run_dir / "engine"
    work.mkdir(parents=True)
    for f in DATA.iterdir():
        if f.is_file() and (f.suffix.lower() in [".py", ".csv"]):
            shutil.copy2(f, work / f.name)

    pyfile = work / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py"
    src = pyfile.read_text(encoding="utf-8")
    src = src.replace("SLIPPAGE = 0.05", f"SLIPPAGE = {params['slippage']!r}")
    src = src.replace("CONTRACT_OZ = 100.0", f"CONTRACT_OZ = {params['contract_oz']!r}")
    src = src.replace("SL_FRACTION = 0.70", f"SL_FRACTION = {params['sl_fraction']!r}")
    src = src.replace("base.candidate_events(H4,2.0)", f"base.candidate_events(H4,{params['zz_mult']!r}, {params['atr_period']!r})")
    if params["strict_full_h1"]:
        src = src.replace(
            "H1=H1.copy().reset_index(drop=True)",
            "H1=H1.loc[H1['n']==60].copy().reset_index(drop=True)"
        )
    pyfile.write_text(src, encoding="utf-8")
    (run_dir / "parameters.json").write_text(json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, pyfile.name],
        cwd=work, capture_output=True, text=True, timeout=600
    )
    (run_dir / "stdout.txt").write_text(proc.stdout, encoding="utf-8")
    (run_dir / "stderr.txt").write_text(proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-5000:] or proc.stdout[-5000:] or f"Exit code {proc.returncode}")

    # Copy produced outputs to the run root for easy access.
    for f in work.glob("E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_*.csv"):
        shutil.copy2(f, run_dir / f.name)
    files = list(run_dir.glob("*.csv"))
    (run_dir / "run_info.json").write_text(json.dumps({
        "created": datetime.now().isoformat(timespec="seconds"),
        "parameters": params,
        "returncode": proc.returncode
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_dir

def list_runs():
    out=[]
    for p in sorted(RUNS.glob("run_*"), reverse=True):
        f=p/"E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_summary.csv"
        if f.exists():
            try:
                s=pd.read_csv(f).iloc[0].to_dict()
                out.append((p,s))
            except Exception:
                pass
    return out

st.set_page_config(page_title="E50 H1 SHORT-only v2", layout="wide")
st.title("E50 H1 SHORT-only v2 — MZ50 / SL70")
st.caption("Локальный тестер. Исходный комплект данных и исходный файл стратегии не перезаписываются. Каждый запуск сохраняется отдельной записью.")

if not DATA.exists() or not (DATA / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py").exists():
    st.error("Не найдены исходные файлы стратегии. app.py должен находиться рядом с E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70.py и CSV.")
    st.stop()

cfg=load_settings()
with st.sidebar:
    st.header("Параметры теста")
    st.caption("TP зафиксирован: MZ50. Направление: SHORT.")
    slippage=st.number_input("Slippage (цена)", min_value=0.0, max_value=5.0, value=float(cfg["slippage"]), step=0.01, format="%.2f")
    sl_fraction=st.number_input("SL fraction", min_value=0.05, max_value=2.0, value=float(cfg["sl_fraction"]), step=0.05, format="%.2f")
    zz_mult=st.number_input("H4 ZigZag multiplier", min_value=0.5, max_value=5.0, value=float(cfg["zz_mult"]), step=0.1, format="%.1f")
    atr_period=st.number_input("H4 ATR period", min_value=2, max_value=100, value=int(cfg["atr_period"]), step=1)
    contract_oz=st.number_input("Contract oz (только расчётный множитель)", min_value=1.0, max_value=10000.0, value=float(cfg["contract_oz"]), step=1.0)
    strict=st.checkbox("Только полные H1 (60 минут)", value=bool(cfg["strict_full_h1"]))
    params={"slippage":slippage,"sl_fraction":sl_fraction,"zz_mult":zz_mult,"atr_period":atr_period,"contract_oz":contract_oz,"strict_full_h1":strict}
    c1,c2=st.columns(2)
    if c1.button("Сохранить параметры", use_container_width=True):
        save_settings(params)
        st.success("Параметры сохранены в settings.json")
    if c2.button("Вернуть исходные", use_container_width=True):
        save_settings(DEFAULTS)
        st.rerun()
    st.divider()
    run_now=st.button("ЗАПУСТИТЬ ТЕСТ", type="primary", use_container_width=True)

if run_now:
    try:
        save_settings(params)
        with st.spinner("Выполняется тестирование на исходных M1/H4 CSV..."):
            run_dir=make_run(params)
        st.session_state["selected_run"]=str(run_dir)
        st.success(f"Запуск завершён и сохранён: {run_dir.name}")
    except Exception as e:
        st.error(f"Ошибка запуска: {e}")

runs=list_runs()
if not runs:
    st.info("Пока нет запусков из интерфейса. Нажми «ЗАПУСТИТЬ ТЕСТ».")
else:
    st.subheader("История запусков")
    hist=[]
    for p,s in runs:
        hist.append({
            "Запуск":p.name,
            "Сделки":int(s.get("filled",0)),
            "TP":int(s.get("TP",0)),
            "SL":int(s.get("SL",0)),
            "Win rate %":round(float(s.get("win_rate",0))*100,2),
            "PF":round(float(s.get("profit_factor",0)),3),
            "Net price units":round(float(s.get("net_usd",0))/float(json.loads((p/"parameters.json").read_text()).get("contract_oz",100)),3)
        })
    st.dataframe(pd.DataFrame(hist), use_container_width=True, hide_index=True)
    names=[p.name for p,_ in runs]
    default_name=Path(st.session_state.get("selected_run", runs[0][0])).name
    idx=names.index(default_name) if default_name in names else 0
    chosen=st.selectbox("Открыть сохранённый запуск", names, index=idx)
    run_dir=RUNS/chosen
    summary_file=run_dir/"E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_summary.csv"
    s=pd.read_csv(summary_file).iloc[0]
    params_file=run_dir/"parameters.json"
    used=json.loads(params_file.read_text(encoding="utf-8"))
    st.subheader("Результаты выбранного запуска")
    cols=st.columns(6)
    cols[0].metric("Сделки", int(s["filled"]))
    cols[1].metric("Win rate", f"{s['win_rate']*100:.2f}%")
    cols[2].metric("Profit Factor", f"{s['profit_factor']:.3f}")
    cols[3].metric("TP / SL", f"{int(s['TP'])} / {int(s['SL'])}")
    cols[4].metric("Net, price units", f"{s['net_usd']/used['contract_oz']:.2f}")
    cols[5].metric("DD, price units", f"{s['max_closed_trade_equity_dd_usd']/used['contract_oz']:.2f}")
    st.write("**Параметры этого запуска**")
    st.json(used)
    tabs=st.tabs(["Сделки","Сигналы","Ордера","Месячная статистика","Журнал запуска"])
    files_map=[
        ("E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_trades.csv",0),
        ("E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_signals.csv",1),
        ("E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_orders.csv",2),
        ("E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_monthly.csv",3)
    ]
    for fname,ti in files_map:
        with tabs[ti]:
            fp=run_dir/fname
            if fp.exists():
                df=pd.read_csv(fp)
                st.dataframe(df,use_container_width=True,hide_index=True)
                st.download_button("Скачать CSV",df.to_csv(index=False).encode("utf-8-sig"),file_name=f"{chosen}_{fname}",mime="text/csv")
    with tabs[4]:
        st.text((run_dir/"stdout.txt").read_text(encoding="utf-8")[-12000:] if (run_dir/"stdout.txt").exists() else "Нет журнала")
        if (run_dir/"stderr.txt").exists():
            err=(run_dir/"stderr.txt").read_text(encoding="utf-8")
            if err: st.warning(err[-5000:])
    # One-click portable backup of the selected run and all its source inputs.
    backup=run_dir/"backup.zip"
    if st.button("Создать ZIP выбранного запуска"):
        with zipfile.ZipFile(backup,"w",zipfile.ZIP_DEFLATED) as z:
            for f in run_dir.rglob("*"):
                if f.is_file() and f.name!="backup.zip":
                    z.write(f,f.relative_to(run_dir))
            for f in DATA.iterdir():
                if f.is_file():
                    z.write(f,Path("source_data")/f.name)
        st.success("ZIP создан.")
    if backup.exists():
        st.download_button("Скачать резервную копию запуска + исходники",backup.read_bytes(),file_name=f"{chosen}_backup.zip",mime="application/zip")

st.divider()
st.caption("Все результаты запусков и параметры хранятся локально в папках runs/run_*. Исходная стратегия и CSV сохраняются отдельно. Денежные значения зависят от расчётного Contract oz; спецификация контракта брокера здесь не подтверждена.")
