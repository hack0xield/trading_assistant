"""E50 H1 SHORT-only experimental v2: TP=MZ50, SL=70% of Entry-to-MZ100."""
import pandas as pd, numpy as np, sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
import e50_atr_backtest as base
M1=base.M1.copy().reset_index(drop=True); H4=base.H4.copy().reset_index(drop=True)
# Construct completed H1 OHLC bars from M1 bid data, aligned to clock hours.
H1=(M1.set_index('timestamp').resample('1h',label='left',closed='left').agg(
    open=('open','first'),high=('high','max'),low=('low','min'),close=('close','last'),
    n=('close','count')).dropna(subset=['open','high','low','close']).reset_index().rename(columns={'timestamp':'bar_open_time'}))
# Use every hour with available M1 data, matching the prior H1 bar construction convention.
H1=H1.copy().reset_index(drop=True)
# --- v2 strategy parameters ---
SLIPPAGE = 0.05                 # model slippage in XAU price units
CONTRACT_OZ = 100.0             # illustrative conversion only; broker contract size unverified
TP_MODE = "MZ50"                # v2: take profit at midpoint between MZ0 and MZ100
SL_FRACTION = 0.70              # v2: stop distance = 70% of (Entry - MZ100)
times=M1.timestamp.values
for c in ['open','high','low','close']: M1['ask_'+c]=M1[c]+M1['spread']
def first_idx(t): return int(np.searchsorted(times,np.datetime64(t),side='left'))

def run_short_only():
    events=[]
    for t,v,d,a,atr in base.candidate_events(H4,2.0):
        events.append((pd.Timestamp(t),0,'zone',(v,d,float(a),float(atr))))
    h=H1.copy(); h['known_time']=h.bar_open_time+pd.Timedelta(hours=1)
    for _,r in h.iterrows(): events.append((pd.Timestamp(r.known_time),1,'h1close',r))
    events.sort(key=lambda z:(z[0],z[1]))
    active=None; prev=None; pending=None; pos=None
    trades=[]; signals=[]; order_log=[]; last_idx=0
    def close_pos(j,px,reason):
        nonlocal pos
        p=pos.copy(); p['exit_time']=M1.timestamp.iloc[j]; p['exit_price']=float(px)
        p['pnl_price']=p['entry']-float(px); p['pnl_usd']=p['pnl_price']*CONTRACT_OZ
        p['duration_min']=j-p['entry_idx']; p['exit_reason']=reason; trades.append(p); pos=None
    def scan_position(end):
        nonlocal last_idx
        if pos is None: last_idx=max(last_idx,end); return
        for j in range(max(pos['entry_idx'],last_idx),end):
            b=M1.iloc[j]
            sl_hit=float(b.ask_high)>=pos['sl']; tp_hit=float(b.ask_low)<=pos['tp']
            if sl_hit:
                raw=max(float(b.ask_open),pos['sl']); close_pos(j,raw+SLIPPAGE,'SL'); break
            if tp_hit:
                raw=min(float(b.ask_open),pos['tp']) if float(b.ask_open)<=pos['tp'] else pos['tp']; close_pos(j,raw+SLIPPAGE,'TP'); break
        last_idx=end
    def scan_pending(end):
        nonlocal pending,pos,last_idx
        if pending is None: last_idx=max(last_idx,end); return
        for j in range(max(pending['start_idx'],last_idx),end):
            b=M1.iloc[j]
            hit_entry=float(b.high)>=pending['e50']; hit_cancel=float(b.low)<=pending['mz0']
            if hit_entry and hit_cancel:
                pending['status']='ambiguous_entry_and_MZ0_same_M1_cancelled'; pending['cancel_time']=M1.timestamp.iloc[j]; order_log.append(pending.copy()); pending=None; break
            if hit_cancel:
                pending['status']='cancelled_MZ0_before_fill'; pending['cancel_time']=M1.timestamp.iloc[j]; order_log.append(pending.copy()); pending=None; break
            if hit_entry:
                raw=float(b.open) if float(b.open)>=pending['e50'] else pending['e50']
                entry = raw - SLIPPAGE

                # v2 SHORT geometry:
                # TP = MZ50 = midpoint(MZ0, MZ100)
                # SL = Entry + 0.70 * (Entry - MZ100)
                if TP_MODE == "MZ50":
                    tp = (pending['mz0'] + pending['mz100']) / 2.0
                else:
                    raise ValueError(f"Unsupported TP_MODE: {TP_MODE}")
                sl = entry + SL_FRACTION * (entry - pending['mz100'])
                if not (sl>entry>tp):
                    pending['status']='invalid_after_fill'; pending['cancel_time']=M1.timestamp.iloc[j]; order_log.append(pending.copy()); pending=None; break
                pos={'direction':'SHORT','entry':entry,'entry_time':M1.timestamp.iloc[j],'entry_idx':j,'tp':tp,'sl':sl,'e50':pending['e50'],'mz0':pending['mz0'],'mz100':pending['mz100'],'signal_time':pending['signal_time'],'zone_version':pending['zone_version'],'anchor':pending['anchor'],'atr':pending['atr'],'fill_mode':'limit_E50_or_better'}
                pending['status']='filled'; pending['fill_time']=M1.timestamp.iloc[j]; pending['fill_price']=entry; order_log.append(pending.copy()); pending=None; last_idx=j
                scan_position(end); return
        last_idx=end
    for t,order,typ,obj in events:
        end=first_idx(t)
        if pos is not None: scan_position(end)
        elif pending is not None: scan_pending(end)
        else: last_idx=max(last_idx,end)
        if typ=='zone':
            v,d,anchor,atr=obj; near=2.0*atr; far=2.5*atr
            mz0=anchor-near if d=='SHORT' else anchor+near
            mz100=anchor-far if d=='SHORT' else anchor+far
            e50=(anchor+(mz0+mz100)/2)/2
            active={'version':v,'direction':d,'anchor':anchor,'atr':atr,'mz0':mz0,'mz100':mz100,'e50':e50,'known':t}; prev=None
            if pending is not None:
                pending['status']='cancelled_new_zone_version'; pending['cancel_time']=t; order_log.append(pending.copy()); pending=None
        else:
            c=float(obj.close)
            if active is None or t<=active['known']: continue
            side=(active['direction']=='SHORT' and c<active['e50']) or (active['direction']=='LONG' and c>active['e50'])
            if active['direction']=='SHORT' and prev is not None and prev['version']==active['version']:
                crossed=prev['close']>active['e50'] and c<active['e50']
                if crossed:
                    sig={'signal_time':t,'zone_version':active['version'],'direction':'SHORT','prev_h1_close':prev['close'],'h1_close':c,'e50':active['e50'],'mz0':active['mz0'],'mz100':active['mz100'],'anchor':active['anchor'],'atr':active['atr']}
                    if pos is not None: sig['status']='blocked_open_position'
                    elif pending is not None: sig['status']='blocked_existing_pending'
                    else:
                        j=first_idx(t); sig['status']='limit_placed' if j<len(M1) else 'no_execution_data'
                        if j<len(M1): pending={'signal_time':t,'zone_version':active['version'],'direction':'SHORT','e50':active['e50'],'mz0':active['mz0'],'mz100':active['mz100'],'anchor':active['anchor'],'atr':active['atr'],'start_idx':j,'status':'pending'}
                    signals.append(sig); prev=None; continue
            prev={'close':c,'version':active['version']} if (side or (active['direction']=='SHORT' and c>=active['e50']) or (active['direction']=='LONG' and c<=active['e50'])) else None
    if pending is not None: scan_pending(len(M1))
    if pos is not None:
        scan_position(len(M1))
        if pos is not None:
            j=len(M1)-1; b=M1.iloc[j]; close_pos(j,float(b.ask_close)+SLIPPAGE,'END_OF_DATA')
    tr=pd.DataFrame(trades); sg=pd.DataFrame(signals); od=pd.DataFrame(order_log)
    if len(tr):
        grosswin=tr.loc[tr.pnl_usd>0,'pnl_usd'].sum(); grossloss=-tr.loc[tr.pnl_usd<0,'pnl_usd'].sum(); eq=tr.pnl_usd.cumsum(); dd=(eq-eq.cummax()).min(); net=tr.pnl_usd.sum(); pf=grosswin/grossloss if grossloss else np.inf
    else: grosswin=grossloss=dd=net=0.; pf=0.
    stats={'signals':len(sg),'orders_placed':int((sg.status=='limit_placed').sum()) if len(sg) else 0,'filled':len(tr),'unfilled_orders':int((od.status!='filled').sum()) if len(od) else 0,'wins':int((tr.pnl_usd>0).sum()) if len(tr) else 0,'losses':int((tr.pnl_usd<0).sum()) if len(tr) else 0,'TP':int((tr.exit_reason=='TP').sum()) if len(tr) else 0,'SL':int((tr.exit_reason=='SL').sum()) if len(tr) else 0,'EOD':int((tr.exit_reason=='END_OF_DATA').sum()) if len(tr) else 0,'net_usd':float(net),'gross_wins_usd':float(grosswin),'gross_losses_usd':float(grossloss),'profit_factor':float(pf),'win_rate':float((tr.pnl_usd>0).mean()) if len(tr) else 0,'max_closed_trade_equity_dd_usd':float(dd),'h1_bars':len(H1)}
    return tr,sg,od,stats

if __name__=='__main__':
    tr,sg,od,s=run_short_only()
    prefix=str(BASE_DIR / 'E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026')
    tr.to_csv(prefix+'_trades.csv',index=False); sg.to_csv(prefix+'_signals.csv',index=False); od.to_csv(prefix+'_orders.csv',index=False)
    if len(tr):
        monthly=tr.assign(month=pd.to_datetime(tr.entry_time).dt.to_period('M').astype(str)).groupby('month').agg(trades=('pnl_usd','size'),net_usd=('pnl_usd','sum'),wins=('pnl_usd',lambda x:(x>0).sum()),losses=('pnl_usd',lambda x:(x<0).sum())).reset_index()
    else: monthly=pd.DataFrame(columns=['month','trades','net_usd','wins','losses'])
    monthly.to_csv(prefix+'_monthly.csv',index=False)
    pd.DataFrame([s]).to_csv(prefix+'_summary.csv',index=False)
    print('STATS',s); print('\nMONTHLY\n',monthly.to_string(index=False)); print('\nTRADES\n',tr[['direction','signal_time','entry_time','entry','tp','sl','exit_time','exit_price','exit_reason','pnl_usd']].to_string(index=False))
