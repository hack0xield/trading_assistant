import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from pathlib import Path
from run_tester import run_and_save, OUT, VARIANT_NAME
import e50_gold_variant_d as vd

st.set_page_config(page_title=VARIANT_NAME, layout="wide")
st.title(VARIANT_NAME)
st.caption("E50 SHORT · Entry E50 · SL70 · MZ50 → MZ75 · таймер 24 часа от первого касания MZ50")
st.markdown("### Зафиксированные правила")
st.write("- Исходная логика E50 и SL70; стоп не переносится.")
st.write("- Первое касание MZ50 запускает 24 часа реального времени.")
st.write("- Выход: MZ75, SL70 или Ask Close первой доступной M1-свечи после истечения 24 часов.")
st.write("- Без BE и частичного закрытия. При конфликте внутри M1 приоритет SL.")
st.info("Это исторический M1-тестер. Он не подключается к MT5 и не отправляет ордера.")
if st.button("ЗАПУСТИТЬ НОВЫЙ ТЕСТ", type="primary", use_container_width=True):
    with st.spinner("Расчёт полной доступной истории M1/H4..."):
        tr, sg, od, stats = run_and_save()
    st.success("Новый прогон завершён. CSV обновлены в папке runs.")

tag = "D1_no_filter" if "D1" in VARIANT_NAME else "D2_anchor_1_4"
sp=OUT/f"{tag}_summary.csv"; tp=OUT/f"{tag}_trades.csv"
sgp=OUT/f"{tag}_signals.csv"; op=OUT/f"{tag}_orders.csv"
if sp.exists() and tp.exists():
    stats=pd.read_csv(sp).iloc[0]
    st.subheader("Результаты последнего сохранённого прогона")
    cols=st.columns(7)
    metrics=[
      ("Сделок", "filled", "{:,.0f}"),("Net P&L, USD","net_usd","{:,.2f}"),
      ("Win Rate","win_rate","{:.1%}"),("Profit Factor","profit_factor","{:.2f}"),
      ("Max Closed DD","max_closed_trade_equity_dd_usd","{:,.2f}"),
      ("Floating DD, close","max_floating_dd_close_usd","{:,.2f}"),
      ("Floating DD, M1 adverse","max_floating_dd_adverse_m1_usd","{:,.2f}")]
    for c,(label,key,fmt) in zip(cols,metrics):
        c.metric(label,fmt.format(float(stats.get(key,0))))
    st.write({
      "Сигналы":int(stats.signals),"Заблокировано Anchor 1–4":int(stats.blocked_first4),
      "MZ75":int(stats.MZ75),"SL":int(stats.SL),"TIME 24H":int(stats.TIME_24H),
      "END OF DATA":int(stats.get("EOD",0)),
      "Максимум одновременных позиций":int(stats.max_concurrent_positions),
      "Пиковый суммарный риск до SL, USD":round(float(stats.peak_open_risk_model_usd),2)
    })
    trades=pd.read_csv(tp)
    trades["entry_time"]=pd.to_datetime(trades.entry_time)
    trades["exit_time"]=pd.to_datetime(trades.exit_time)
    st.subheader("Визуальный разбор сделок")
    if len(trades):
        ix=st.slider("Номер сделки",1,len(trades),1)-1
        tr=trades.iloc[ix]
        m1=vd.base.M1.copy()
        m1["timestamp"]=pd.to_datetime(m1.timestamp)
        entry=pd.Timestamp(tr.entry_time)
        exit_t=pd.Timestamp(tr.exit_time)
        # Context chart may include bars outside the trade; playback is strictly bounded by entry/exit.
        left=entry-pd.Timedelta(hours=3); right=exit_t+pd.Timedelta(hours=2)
        full_view=m1[(m1.timestamp>=left)&(m1.timestamp<=right)].copy()
        lifecycle=m1[(m1.timestamp>=entry)&(m1.timestamp<=exit_t)].copy()
        st.caption("Воспроизведение ограничено временем жизни сделки. График включает контекст до входа и после выхода.")
        if len(lifecycle)>1:
            play_ix=st.slider("Время внутри сделки",0,len(lifecycle)-1,
                min(len(lifecycle)-1,max(0,int(len(lifecycle)*0.7))),
                key=f"play_{tag}_{ix}",format="")
            play_time=pd.Timestamp(lifecycle.iloc[play_ix].timestamp)
            ext_start=pd.to_datetime(tr.get("extension_start_time",pd.NaT),errors="coerce")
            if play_time>=exit_t:
                st.write(f"Сделка закрыта: {exit_t} · Причина: {tr.exit_reason}")
            elif pd.notna(ext_start) and play_time>=ext_start:
                elapsed=max(0.0,(play_time-ext_start).total_seconds()/3600.0)
                remaining=max(0.0,24.0-elapsed)
                st.write(f"Первое касание MZ50: {ext_start} · Прошло: {elapsed:.2f} ч · До тайм-аута: {remaining:.2f} ч")
            elif pd.notna(ext_start):
                st.write(f"Первое касание MZ50 ещё впереди: {ext_start}")
            else:
                st.write("MZ50 ещё не достигнута в рамках этой сделки.")
        # Downsample context for speed, then always restore exact event candles.
        view=full_view
        if len(view)>1200:
            stride=max(1,int(np.ceil(len(view)/1200)))
            sampled=view.iloc[::stride]
            event_times=[entry,exit_t]
            ext_start=pd.to_datetime(tr.get("extension_start_time",pd.NaT),errors="coerce")
            if pd.notna(ext_start): event_times.append(ext_start)
            event_rows=view[view.timestamp.isin(event_times)]
            view=pd.concat([sampled,event_rows]).drop_duplicates(subset="timestamp").sort_values("timestamp")
        fig=go.Figure(data=[go.Candlestick(x=view.timestamp,open=view.open,high=view.high,low=view.low,close=view.close,name="Bid M1")])
        if len(lifecycle)>1:
            fig.add_vline(x=play_time,line_color="#9467bd",line_dash="dot",annotation_text="Выбранное время")
        fig.add_annotation(text="Свечи: Bid OHLC · Исполнение SHORT/SL/TP в движке: синтетический Ask OHLC (Bid + spread).",
                           xref="paper",yref="paper",x=0,y=1.08,showarrow=False,align="left")
        for y,nm,col in [(tr.entry,"Entry E50","#2878d0"),(tr.sl,"SL70","#d62728"),(tr.mz50,"MZ50","#e0a000"),(tr.mz75,"MZ75","#2ca02c")]:
            fig.add_hline(y=float(y),line_dash="dash",annotation_text=nm)
        fig.add_vline(x=entry,line_color="#2878d0",annotation_text="Вход")
        fig.add_vline(x=exit_t,line_color="#d62728",annotation_text=str(tr.exit_reason))
        fig.update_layout(height=600,xaxis_rangeslider_visible=False,title=f"Сделка {int(tr.get('trade_no',ix+1))}: {tr.exit_reason} · P&L ${tr.pnl_usd:,.2f}")
        st.plotly_chart(fig,use_container_width=True)
        st.dataframe(pd.DataFrame([{
          "Вход":tr.entry_time,"Выход":tr.exit_time,"Entry":tr.entry,"SL70":tr.sl,
          "MZ50":tr.mz50,"MZ75":tr.mz75,"Причина":tr.exit_reason,"P&L USD":tr.pnl_usd,
          "Время от MZ50 до выхода, мин":tr.get("extension_duration_min",np.nan)
        }]),use_container_width=True,hide_index=True)
    tabs=st.tabs(["Журнал сделок","Сигналы","Ордера","Месячная статистика"])
    with tabs[0]:
        if "trade_no" not in trades.columns: trades.insert(0,"trade_no",np.arange(1,len(trades)+1))
        st.dataframe(trades.rename(columns={"trade_no":"№ сделки"}),use_container_width=True,hide_index=True)
    with tabs[1]:
        if sgp.exists(): st.dataframe(pd.read_csv(sgp),use_container_width=True,hide_index=True)
    with tabs[2]:
        if op.exists(): st.dataframe(pd.read_csv(op),use_container_width=True,hide_index=True)
    with tabs[3]:
        trades["month"]=trades.exit_time.dt.strftime("%Y-%m")
        st.dataframe(trades.groupby("month").agg(
          Сделки=("pnl_usd","size"),Net_PnL=("pnl_usd","sum"),
          Плюсовые=("pnl_usd",lambda x:(x>0).sum()),Минусовые=("pnl_usd",lambda x:(x<0).sum())
        ).reset_index(),use_container_width=True,hide_index=True)
    st.caption("График показывает Bid OHLC. Исполнение SHORT, SL и TP рассчитывается по синтетическому Ask OHLC = Bid + spread. Floating DD по Ask High — отдельная внутриминутная стресс-кривая; одновременность экстремумов разных позиций не гарантируется. Комиссия и swap не включены.")
else:
    st.warning("Нет сохранённого прогона. Нажми «ЗАПУСТИТЬ НОВЫЙ ТЕСТ».")
