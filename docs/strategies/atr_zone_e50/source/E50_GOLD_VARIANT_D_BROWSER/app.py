from pathlib import Path
from datetime import datetime
import json, zipfile, shutil
import pandas as pd
import streamlit as st
from e50_gold_variant_d import run_variant

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / 'runs'
RUNS.mkdir(exist_ok=True)

st.set_page_config(page_title='E50 Gold — Variant D', layout='wide')
st.title('E50 Gold — Variant D')
st.caption('Отдельный браузерный тестер. SHORT only · H4 zones · H1 signal · M1 execution · unlimited positions.')

with st.sidebar:
    st.header('Режим теста')
    choice = st.radio('Вариант для просмотра', ['D — без фильтра (контроль)', 'D — исключать Anchor updates 1–4'], index=0)
    st.markdown('**Зафиксированные параметры**')
    st.write('TP: MZ50')
    st.write('SL: 70% от Entry до MZ100')
    st.write('H4 ATR: Wilder(14)')
    st.write('H4 ZigZag: 2.0 × ATR')
    st.write('Slippage: 0.05 XAU')
    st.write('Модельный контракт: 100 oz')
    st.write('Одновременные позиции: без лимита')
    run_btn = st.button('ЗАПУСТИТЬ ОБА ПРОГОНА', type='primary', use_container_width=True)

if run_btn:
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    out = RUNS / f'run_{stamp}'
    out.mkdir(parents=True, exist_ok=True)
    with st.spinner('Выполняются два независимых прогона на исходных данных XAUUSD...'):
        tr0, sg0, od0, s0 = run_variant(False)
        tr1, sg1, od1, s1 = run_variant(True)
        tagdata = {
            'created': datetime.now().isoformat(timespec='seconds'),
            'instrument': 'XAUUSDb', 'period': '2026-01-02 through 2026-12-15',
            'execution': {'slippage_xau': 0.05, 'contract_oz_model': 100, 'spread': 'source M1 spread_points × 0.01', 'commission': 'excluded', 'swap': 'excluded'},
            'strategy': {'direction':'SHORT only','TP':'MZ50','SL':'Entry + 0.70 × (Entry − MZ100)','H4_ATR':'Wilder(14)','H4_ZigZag':'2.0 × ATR','position_cap':'unlimited'},
            'results': {'D_baseline':s0,'D_no_first4':s1}
        }
        for tag, tr, sg, od, stats in [('D_baseline',tr0,sg0,od0,s0),('D_no_first4',tr1,sg1,od1,s1)]:
            tr.to_csv(out/f'{tag}_trades.csv',index=False)
            sg.to_csv(out/f'{tag}_signals.csv',index=False)
            od.to_csv(out/f'{tag}_orders.csv',index=False)
            pd.DataFrame([stats]).to_csv(out/f'{tag}_summary.csv',index=False)
        # Counterfactual audit: outcomes of blocked signals in the unfiltered D run.
        blocked = sg1.loc[sg1.status.eq('blocked_first4_anchor')].copy()
        base_trades = tr0.copy()
        if not blocked.empty and not base_trades.empty:
            audit = blocked.merge(base_trades[['signal_time','exit_reason','pnl_usd','entry_time','exit_time']], on='signal_time', how='left')
        else:
            audit = blocked.copy()
        audit.to_csv(out/'first4_blocked_signal_counterfactual.csv',index=False)
        (out/'run_info.json').write_text(json.dumps(tagdata,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
        st.session_state['last_run'] = str(out)

runs = sorted(RUNS.glob('run_*'), reverse=True)
if not runs:
    st.info('Запусков пока нет. Нажми «ЗАПУСТИТЬ ОБА ПРОГОНА».')
    st.stop()

run_names = [p.name for p in runs]
last = Path(st.session_state.get('last_run', str(runs[0]))).name
selected_run = st.selectbox('Архив результатов', run_names, index=run_names.index(last) if last in run_names else 0)
run_dir = RUNS / selected_run
info = json.loads((run_dir/'run_info.json').read_text(encoding='utf-8'))

summary = pd.DataFrame([
    {'Вариант':'D — без фильтра', **info['results']['D_baseline']},
    {'Вариант':'D — без Anchor 1–4', **info['results']['D_no_first4']}
])
view_key = 'D_baseline' if choice.startswith('D — без фильтра') else 'D_no_first4'
view_tag = 'D_baseline' if view_key == 'D_baseline' else 'D_no_first4'
view_title = 'D — без фильтра' if view_key == 'D_baseline' else 'D — исключать Anchor updates 1–4'

st.subheader('Сравнение двух прогонов')
cols = ['Вариант','signals','blocked_first4','orders_placed','filled','TP','SL','win_rate','profit_factor','net_usd','max_closed_trade_equity_dd_usd','max_concurrent_positions','peak_open_risk_model_usd']
show = summary[cols].copy()
show['win_rate'] = (show['win_rate']*100).round(2)
for c in ['net_usd','max_closed_trade_equity_dd_usd','peak_open_risk_model_usd']:
    show[c] = show[c].round(2)
show['profit_factor'] = show['profit_factor'].round(4)
st.dataframe(show, use_container_width=True, hide_index=True)

s = info['results'][view_key]
st.subheader(f'Выбранный результат: {view_title}')
metrics = st.columns(6)
metrics[0].metric('Сделки', int(s['filled']))
metrics[1].metric('Win rate', f"{s['win_rate']*100:.2f}%")
metrics[2].metric('Profit Factor', f"{s['profit_factor']:.3f}")
metrics[3].metric('TP / SL', f"{int(s['TP'])} / {int(s['SL'])}")
metrics[4].metric('Net P&L, модельный USD', f"${s['net_usd']:,.2f}")
metrics[5].metric('Max DD, модельный USD', f"${s['max_closed_trade_equity_dd_usd']:,.2f}")
st.caption('USD рассчитан по условному множителю 100 oz. Спецификация контракта брокера не подтверждена; комиссия и swap не включены. DD — по закрытым сделкам, не floating equity DD.')

audit_path = run_dir/'first4_blocked_signal_counterfactual.csv'
if audit_path.exists():
    audit = pd.read_csv(audit_path)
    if len(audit):
        filled = audit.dropna(subset=['exit_reason'])
        st.subheader('Что произошло бы с заблокированными сигналами в контрольном D')
        a,b,c,d = st.columns(4)
        a.metric('Заблокировано сигналов',len(audit))
        b.metric('Стали бы сделками',len(filled))
        c.metric('TP / SL',f"{int((filled.exit_reason=='TP').sum())} / {int((filled.exit_reason=='SL').sum())}")
        csum = filled.pnl_usd.sum() if len(filled) else 0
        d.metric('Их суммарный P&L',f'${csum:,.2f}')

tabs = st.tabs(['Сделки','Сигналы','Ордера','Аудит заблокированных сигналов','Параметры'])
for tab, filename, title in [
    (tabs[0],f'{view_tag}_trades.csv','Сделки'),
    (tabs[1],f'{view_tag}_signals.csv','Сигналы'),
    (tabs[2],f'{view_tag}_orders.csv','Ордера'),
    (tabs[3],'first4_blocked_signal_counterfactual.csv','Аудит'),
]:
    with tab:
        df = pd.read_csv(run_dir/filename)
        st.dataframe(df,use_container_width=True,hide_index=True)
        st.download_button('Скачать CSV',df.to_csv(index=False).encode('utf-8-sig'),file_name=filename,mime='text/csv',key='dl_'+filename+'_'+selected_run)
with tabs[4]:
    st.json(info)

zip_path = run_dir/'results_and_logs.zip'
if st.button('Собрать ZIP результатов этого запуска'):
    with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as z:
        for f in run_dir.iterdir():
            if f.is_file() and f.name != zip_path.name:
                z.write(f,f.name)
if zip_path.exists():
    st.download_button('Скачать ZIP результатов',zip_path.read_bytes(),file_name=f'{selected_run}_results.zip',mime='application/zip')
