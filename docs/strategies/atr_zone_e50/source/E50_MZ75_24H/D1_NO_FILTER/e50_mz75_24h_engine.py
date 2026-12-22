"""E50_EXP_005 experiment 1: after MZ50 extend SHORT to MZ75, max 24h, original SL unchanged.
Separate experimental module; imports frozen Variant D engine/data read-only.
"""
from pathlib import Path
import sys
import pandas as pd
import numpy as np
BASE_DIR=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE_DIR))
import e50_gold_variant_d as vd
import E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70 as strat
base=vd.base

def run_mz75_24h(exclude_first4=False, hold_hours=24):
    ordinal_by_version=vd.anchor_ordinals(); events=[]
    for t,v,d,a,atr in base.candidate_events(base.H4,2.0):
        events.append((pd.Timestamp(t),0,'zone',(v,d,float(a),float(atr),ordinal_by_version.get(int(v),0))))
    h=strat.H1.copy(); h['known_time']=h.bar_open_time+pd.Timedelta(hours=1)
    for _,r in h.iterrows(): events.append((pd.Timestamp(r.known_time),1,'h1close',r))
    events.sort(key=lambda z:(z[0],z[1]))
    active=None; prev=None; pendings=[]; positions=[]; trades=[]; signals=[]; order_log=[]; order_id=0
    hold_minutes=int(hold_hours*60)  # retained for reporting compatibility; timeout uses elapsed timestamps

    def scan_to(end):
        nonlocal pendings,positions
        rem=[]
        for q in pendings:
            done=False
            for j in range(max(q['start_idx'],q.get('last_idx',q['start_idx'])),end):
                b=base.M1.iloc[j]
                hit_entry=float(b.high)>=q['e50']; hit_cancel=float(b.low)<=q['mz0']
                if hit_entry and hit_cancel:
                    q['status']='ambiguous_entry_and_MZ0_same_M1_cancelled'; q['cancel_time']=base.M1.timestamp.iloc[j]; order_log.append(q.copy()); done=True; break
                if hit_cancel:
                    q['status']='cancelled_MZ0_before_fill'; q['cancel_time']=base.M1.timestamp.iloc[j]; order_log.append(q.copy()); done=True; break
                if hit_entry:
                    raw=float(b.open) if float(b.open)>=q['e50'] else q['e50']; entry=raw-strat.SLIPPAGE
                    mz50=(q['mz0']+q['mz100'])/2.0
                    mz75=q['mz0']+0.75*(q['mz100']-q['mz0'])
                    sl=entry+strat.SL_FRACTION*(entry-q['mz100'])
                    if not (sl>entry>mz50>mz75):
                        q['status']='invalid_after_fill'; q['cancel_time']=base.M1.timestamp.iloc[j]; order_log.append(q.copy()); done=True; break
                    pos={'direction':'SHORT','entry':entry,'entry_time':base.M1.timestamp.iloc[j],
                         'entry_idx':j,'last_idx':j,'tp':mz50,'mz50':mz50,'mz75':mz75,'sl':sl,
                         'e50':q['e50'],'mz0':q['mz0'],'mz100':q['mz100'],'signal_time':q['signal_time'],
                         'zone_version':q['zone_version'],'anchor':q['anchor'],'atr':q['atr'],
                         'anchor_update':q['anchor_update'],'fill_mode':'limit_E50_or_better',
                         'order_id':q['order_id'],'extension_active':False,'extension_start_idx':None}
                    positions.append(pos); q['status']='filled'; q['fill_time']=base.M1.timestamp.iloc[j]; q['fill_price']=entry
                    order_log.append(q.copy()); done=True; break
            if not done: q['last_idx']=end; rem.append(q)
        pendings=rem

        still=[]
        for p in positions:
            closed=False
            for j in range(max(p['entry_idx'],p.get('last_idx',p['entry_idx'])),end):
                b=base.M1.iloc[j]; sl_hit=float(b.ask_high)>=p['sl']
                if not p['extension_active']:
                    mz50_hit=float(b.ask_low)<=p['mz50']
                    if sl_hit:
                        raw=max(float(b.ask_open),p['sl']); exitpx=raw+strat.SLIPPAGE; reason='SL'
                    elif mz50_hit:
                        p['extension_active']=True; p['extension_start_idx']=j
                        p['extension_start_time']=base.M1.timestamp.iloc[j]
                        # MZ75 may also be reached in the same M1 bar; SL has priority.
                        mz75_hit=float(b.ask_low)<=p['mz75']
                        if mz75_hit:
                            raw=float(b.ask_open) if float(b.ask_open)<=p['mz75'] else p['mz75']
                            exitpx=raw+strat.SLIPPAGE; reason='MZ75'
                        else:
                            continue
                    else:
                        continue
                else:
                    mz75_hit=float(b.ask_low)<=p['mz75']
                    timed_out=(pd.Timestamp(base.M1.timestamp.iloc[j])-pd.Timestamp(p['extension_start_time'])) >= pd.Timedelta(hours=hold_hours)
                    if sl_hit:
                        raw=max(float(b.ask_open),p['sl']); exitpx=raw+strat.SLIPPAGE; reason='SL'
                    elif mz75_hit:
                        raw=float(b.ask_open) if float(b.ask_open)<=p['mz75'] else p['mz75']
                        exitpx=raw+strat.SLIPPAGE; reason='MZ75'
                    elif timed_out:
                        exitpx=float(b.ask_close)+strat.SLIPPAGE; reason='TIME_24H'
                    else:
                        continue
                q=p.copy(); q['exit_time']=base.M1.timestamp.iloc[j]; q['exit_price']=float(exitpx)
                q['pnl_price']=q['entry']-float(exitpx); q['pnl_usd']=q['pnl_price']*strat.CONTRACT_OZ
                q['duration_min']=int((pd.Timestamp(q['exit_time'])-pd.Timestamp(q['entry_time'])).total_seconds()//60); q['exit_idx']=j; q['exit_reason']=reason
                q['extension_duration_min']=int((pd.Timestamp(q['exit_time'])-pd.Timestamp(q['extension_start_time'])).total_seconds()//60) if q.get('extension_start_time') is not None else 0
                trades.append(q); closed=True; break
            if not closed: p['last_idx']=end; still.append(p)
        positions=still

    for t,order,typ,obj in events:
        end=strat.first_idx(t); scan_to(end)
        if typ=='zone':
            v,d,anchor,atr,au=obj; near=2*atr; far=2.5*atr
            mz0=anchor-near if d=='SHORT' else anchor+near
            mz100=anchor-far if d=='SHORT' else anchor+far
            e50=(anchor+(mz0+mz100)/2)/2
            active={'version':v,'direction':d,'anchor':anchor,'atr':atr,'mz0':mz0,'mz100':mz100,'e50':e50,'known':t,'anchor_update':au}
            if pendings:
                for q in pendings: q['status']='cancelled_new_zone_version'; q['cancel_time']=t; order_log.append(q.copy())
                pendings=[]
        else:
            c=float(obj.close)
            if active is None or t<=active['known']: continue
            side=(active['direction']=='SHORT' and c<active['e50']) or (active['direction']=='LONG' and c>active['e50'])
            if active['direction']=='SHORT' and prev is not None and prev['version']==active['version']:
                crossed=prev['close']>active['e50'] and c<active['e50']
                if crossed:
                    sig={'signal_time':t,'zone_version':active['version'],'direction':'SHORT','prev_h1_close':prev['close'],'h1_close':c,'e50':active['e50'],'mz0':active['mz0'],'mz100':active['mz100'],'anchor':active['anchor'],'atr':active['atr'],'anchor_update':active['anchor_update']}
                    if exclude_first4 and 1<=int(active['anchor_update'])<=4: sig['status']='blocked_first4_anchor'
                    else:
                        sig['status']='limit_placed'; order_id+=1
                        pendings.append({'order_id':order_id,'signal_time':t,'zone_version':active['version'],'direction':'SHORT','e50':active['e50'],'mz0':active['mz0'],'mz100':active['mz100'],'anchor':active['anchor'],'atr':active['atr'],'anchor_update':active['anchor_update'],'start_idx':strat.first_idx(t),'status':'pending'})
                    signals.append(sig); prev=None; continue
            prev={'close':c,'version':active['version']} if (side or (active['direction']=='SHORT' and c>=active['e50']) or (active['direction']=='LONG' and c<=active['e50'])) else None
    scan_to(len(base.M1))
    if len(base.M1):
        j=len(base.M1)-1; b=base.M1.iloc[j]
        for p in positions:
            q=p.copy(); q['exit_time']=b.timestamp; q['exit_price']=float(b.ask_close)+strat.SLIPPAGE
            q['pnl_price']=q['entry']-q['exit_price']; q['pnl_usd']=q['pnl_price']*strat.CONTRACT_OZ
            q['duration_min']=int((pd.Timestamp(q['exit_time'])-pd.Timestamp(q['entry_time'])).total_seconds()//60); q['exit_idx']=j; q['exit_reason']='END_OF_DATA'; q['extension_duration_min']=int((pd.Timestamp(q['exit_time'])-pd.Timestamp(q['extension_start_time'])).total_seconds()//60) if q.get('extension_start_time') is not None else 0; trades.append(q)
    tr=pd.DataFrame(trades); sg=pd.DataFrame(signals); od=pd.DataFrame(order_log)
    if len(tr): tr.insert(0, 'trade_no', np.arange(1, len(tr)+1, dtype=int))
    if len(tr):
        gw=tr.loc[tr.pnl_usd>0,'pnl_usd'].sum(); gl=-tr.loc[tr.pnl_usd<0,'pnl_usd'].sum(); eq=tr.sort_values('exit_time').pnl_usd.cumsum()
        dd=(eq-eq.cummax()).min(); net=tr.pnl_usd.sum(); pf=gw/gl if gl else np.inf
    else: gw=gl=dd=net=0.; pf=0.
    stats={'signals':len(sg),'blocked_first4':int((sg.status=='blocked_first4_anchor').sum()) if len(sg) else 0,
           'orders_placed':int((sg.status=='limit_placed').sum()) if len(sg) else 0,'filled':len(tr),
           'unfilled_orders':int((od.status!='filled').sum()) if len(od) else 0,
           'MZ75':int((tr.exit_reason=='MZ75').sum()) if len(tr) else 0,
           'SL':int((tr.exit_reason=='SL').sum()) if len(tr) else 0,
           'TIME_24H':int((tr.exit_reason=='TIME_24H').sum()) if len(tr) else 0,
           'EOD':int((tr.exit_reason=='END_OF_DATA').sum()) if len(tr) else 0,
           'wins':int((tr.pnl_usd>0).sum()) if len(tr) else 0,'losses':int((tr.pnl_usd<0).sum()) if len(tr) else 0,
           'win_rate':float((tr.pnl_usd>0).mean()) if len(tr) else 0.,'gross_wins_usd':float(gw),'gross_losses_usd':float(gl),
           'net_usd':float(net),'profit_factor':float(pf),'max_closed_trade_equity_dd_usd':float(dd),
           'max_concurrent_positions':0,'peak_open_risk_model_usd':0.0}
    if len(tr):
        diffs=np.zeros(len(base.M1)+1,dtype=int); riskdiff=np.zeros(len(base.M1)+1)
        for _,r in tr.iterrows():
            a=int(r.entry_idx); b=min(max(int(np.searchsorted(base.M1.timestamp.values,np.datetime64(pd.Timestamp(r.exit_time)),side='left')),a),len(base.M1)-1)
            diffs[a]+=1; diffs[b+1]-=1; riskdiff[a]+=(r.sl-r.entry)*strat.CONTRACT_OZ; riskdiff[b+1]-=(r.sl-r.entry)*strat.CONTRACT_OZ
        stats['max_concurrent_positions']=int(np.cumsum(diffs[:-1]).max()); stats['peak_open_risk_model_usd']=float(np.cumsum(riskdiff[:-1]).max())

    # Portfolio-level M1 mark-to-market: SHORT positions marked using Ask Close;
    # adverse intrabar approximation uses Ask High. Exit-bar PnL is realized only.
    if len(tr):
        n=len(base.M1)
        realized=np.zeros(n, dtype=float)
        floating_close=np.zeros(n, dtype=float)
        floating_adverse=np.zeros(n, dtype=float)
        open_count=np.zeros(n, dtype=int)
        open_risk=np.zeros(n, dtype=float)
        ask_close=base.M1.ask_close.to_numpy(dtype=float)
        ask_high=base.M1.ask_high.to_numpy(dtype=float)
        for _,r in tr.iterrows():
            a=max(0,int(r.entry_idx)); x=min(n-1,int(r.get('exit_idx',n-1)))
            realized[x]+=float(r.pnl_usd)
            if x>a:
                ix=slice(a,x)
                floating_close[ix]+=(float(r.entry)-ask_close[ix])*strat.CONTRACT_OZ
                floating_adverse[ix]+=(float(r.entry)-ask_high[ix])*strat.CONTRACT_OZ
                open_count[ix]+=1
                open_risk[ix]+=(float(r.sl)-float(r.entry))*strat.CONTRACT_OZ
        eq_close=np.cumsum(realized)+floating_close
        eq_adverse=np.cumsum(realized)+floating_adverse
        peak_close=np.maximum.accumulate(np.maximum(eq_close,0.0))
        peak_adverse=np.maximum.accumulate(np.maximum(eq_adverse,0.0))
        stats['max_floating_dd_close_usd']=float(np.min(eq_close-peak_close))
        stats['max_floating_dd_adverse_m1_usd']=float(np.min(eq_adverse-peak_adverse))
        stats['max_concurrent_positions']=int(open_count.max())
        stats['peak_open_risk_model_usd']=float(open_risk.max())
    else:
        stats['max_floating_dd_close_usd']=0.0
        stats['max_floating_dd_adverse_m1_usd']=0.0
    
    return tr,sg,od,stats

if __name__=='__main__':
    out=BASE_DIR/'runs'/'EXP_005_MZ75_24H_ELAPSED_TIMER'; out.mkdir(parents=True,exist_ok=True)
    for filt in (False,True):
        tr,sg,od,s=run_mz75_24h(filt)
        tag='D_no_first4' if filt else 'D_baseline'
        tr.to_csv(out/f'{tag}_trades.csv',index=False); sg.to_csv(out/f'{tag}_signals.csv',index=False); od.to_csv(out/f'{tag}_orders.csv',index=False)
        pd.DataFrame([s]).to_csv(out/f'{tag}_summary.csv',index=False)
        print(tag,s)
