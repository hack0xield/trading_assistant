"""E50 Gold Variant D: unlimited concurrent positions; optional first-four-anchor filter.
Independent replay module. Baseline v2 files are imported/read-only.
"""
from pathlib import Path
import sys
import pandas as pd
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
import e50_atr_backtest as base
import E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70 as strat


def anchor_ordinals():
    """Causal ordinal: SHORT candidate updates count within an upward H4 leg; LONG reversal resets."""
    out = {}
    n = 0
    for t, version, direction, anchor, atr in base.candidate_events(base.H4, 2.0):
        if direction == "LONG":
            n = 0
            out[int(version)] = 0
        else:
            n += 1
            out[int(version)] = n
    return out


def run_variant(exclude_first4=False):
    ordinal_by_version = anchor_ordinals()
    events = []
    for t, v, d, a, atr in base.candidate_events(base.H4, 2.0):
        events.append((pd.Timestamp(t), 0, 'zone', (v, d, float(a), float(atr), ordinal_by_version.get(int(v), 0))))
    h = strat.H1.copy()
    h['known_time'] = h.bar_open_time + pd.Timedelta(hours=1)
    for _, r in h.iterrows():
        events.append((pd.Timestamp(r.known_time), 1, 'h1close', r))
    events.sort(key=lambda z: (z[0], z[1]))

    active = None
    prev = None
    pendings = []
    positions = []
    trades = []
    signals = []
    order_log = []
    order_id = 0

    def scan_to(end):
        nonlocal pendings, positions
        remaining = []
        for q in pendings:
            done = False
            for j in range(max(q['start_idx'], q.get('last_idx', q['start_idx'])), end):
                b = base.M1.iloc[j]
                hit_entry = float(b.high) >= q['e50']
                hit_cancel = float(b.low) <= q['mz0']
                if hit_entry and hit_cancel:
                    q['status'] = 'ambiguous_entry_and_MZ0_same_M1_cancelled'
                    q['cancel_time'] = base.M1.timestamp.iloc[j]
                    order_log.append(q.copy()); done = True; break
                if hit_cancel:
                    q['status'] = 'cancelled_MZ0_before_fill'
                    q['cancel_time'] = base.M1.timestamp.iloc[j]
                    order_log.append(q.copy()); done = True; break
                if hit_entry:
                    raw = float(b.open) if float(b.open) >= q['e50'] else q['e50']
                    entry = raw - strat.SLIPPAGE
                    tp = (q['mz0'] + q['mz100']) / 2.0
                    sl = entry + strat.SL_FRACTION * (entry - q['mz100'])
                    if not (sl > entry > tp):
                        q['status'] = 'invalid_after_fill'
                        q['cancel_time'] = base.M1.timestamp.iloc[j]
                        order_log.append(q.copy()); done = True; break
                    pos = {
                        'direction':'SHORT','entry':entry,'entry_time':base.M1.timestamp.iloc[j],
                        'entry_idx':j,'last_idx':j,'tp':tp,'sl':sl,'e50':q['e50'],
                        'mz0':q['mz0'],'mz100':q['mz100'],'signal_time':q['signal_time'],
                        'zone_version':q['zone_version'],'anchor':q['anchor'],'atr':q['atr'],
                        'anchor_update':q['anchor_update'],'fill_mode':'limit_E50_or_better',
                        'order_id':q['order_id']
                    }
                    positions.append(pos)
                    q['status'] = 'filled'; q['fill_time'] = base.M1.timestamp.iloc[j]; q['fill_price'] = entry
                    order_log.append(q.copy()); done = True; break
            if not done:
                q['last_idx'] = end
                remaining.append(q)
        pendings = remaining

        still = []
        for p in positions:
            closed = False
            for j in range(max(p['entry_idx'], p.get('last_idx', p['entry_idx'])), end):
                b = base.M1.iloc[j]
                sl_hit = float(b.ask_high) >= p['sl']
                tp_hit = float(b.ask_low) <= p['tp']
                if sl_hit:
                    raw = max(float(b.ask_open), p['sl']); exitpx = raw + strat.SLIPPAGE; reason = 'SL'
                elif tp_hit:
                    raw = float(b.ask_open) if float(b.ask_open) <= p['tp'] else p['tp']
                    exitpx = raw + strat.SLIPPAGE; reason = 'TP'
                else:
                    continue
                q = p.copy(); q['exit_time'] = base.M1.timestamp.iloc[j]; q['exit_price'] = float(exitpx)
                q['pnl_price'] = q['entry'] - float(exitpx); q['pnl_usd'] = q['pnl_price'] * strat.CONTRACT_OZ
                q['duration_min'] = j - q['entry_idx']; q['exit_reason'] = reason
                trades.append(q); closed = True; break
            if not closed:
                p['last_idx'] = end
                still.append(p)
        positions = still

    for t, order, typ, obj in events:
        end = strat.first_idx(t)
        scan_to(end)
        if typ == 'zone':
            v, d, anchor, atr, anchor_update = obj
            near = 2.0 * atr; far = 2.5 * atr
            mz0 = anchor - near if d == 'SHORT' else anchor + near
            mz100 = anchor - far if d == 'SHORT' else anchor + far
            e50 = (anchor + (mz0 + mz100) / 2.0) / 2.0
            active = {'version':v,'direction':d,'anchor':anchor,'atr':atr,'mz0':mz0,'mz100':mz100,
                      'e50':e50,'known':t,'anchor_update':anchor_update}
            if pendings:
                for q in pendings:
                    q['status'] = 'cancelled_new_zone_version'; q['cancel_time'] = t; order_log.append(q.copy())
                pendings = []
        else:
            c = float(obj.close)
            if active is None or t <= active['known']:
                continue
            side = (active['direction'] == 'SHORT' and c < active['e50']) or (active['direction'] == 'LONG' and c > active['e50'])
            if active['direction'] == 'SHORT' and prev is not None and prev['version'] == active['version']:
                crossed = prev['close'] > active['e50'] and c < active['e50']
                if crossed:
                    sig = {'signal_time':t,'zone_version':active['version'],'direction':'SHORT',
                           'prev_h1_close':prev['close'],'h1_close':c,'e50':active['e50'],
                           'mz0':active['mz0'],'mz100':active['mz100'],'anchor':active['anchor'],
                           'atr':active['atr'],'anchor_update':active['anchor_update']}
                    if exclude_first4 and 1 <= int(active['anchor_update']) <= 4:
                        sig['status'] = 'blocked_first4_anchor'
                    else:
                        sig['status'] = 'limit_placed'
                        order_id += 1
                        pendings.append({'order_id':order_id,'signal_time':t,'zone_version':active['version'],
                                         'direction':'SHORT','e50':active['e50'],'mz0':active['mz0'],
                                         'mz100':active['mz100'],'anchor':active['anchor'],'atr':active['atr'],
                                         'anchor_update':active['anchor_update'],'start_idx':strat.first_idx(t),
                                         'status':'pending'})
                    signals.append(sig); prev = None; continue
            prev = {'close':c,'version':active['version']} if (side or (active['direction']=='SHORT' and c >= active['e50']) or (active['direction']=='LONG' and c <= active['e50'])) else None

    scan_to(len(base.M1))
    if len(base.M1):
        j = len(base.M1) - 1; b = base.M1.iloc[j]
        for p in positions:
            q = p.copy(); q['exit_time'] = b.timestamp; q['exit_price'] = float(b.ask_close) + strat.SLIPPAGE
            q['pnl_price'] = q['entry'] - q['exit_price']; q['pnl_usd'] = q['pnl_price'] * strat.CONTRACT_OZ
            q['duration_min'] = j - q['entry_idx']; q['exit_reason'] = 'END_OF_DATA'; trades.append(q)

    tr = pd.DataFrame(trades); sg = pd.DataFrame(signals); od = pd.DataFrame(order_log)
    if len(tr):
        grosswin = tr.loc[tr.pnl_usd > 0, 'pnl_usd'].sum()
        grossloss = -tr.loc[tr.pnl_usd < 0, 'pnl_usd'].sum()
        eq = tr.sort_values('exit_time').pnl_usd.cumsum()
        dd = (eq - eq.cummax()).min(); net = tr.pnl_usd.sum()
        pf = grosswin / grossloss if grossloss else np.inf
    else:
        grosswin = grossloss = dd = net = 0.0; pf = 0.0
    wins = int((tr.pnl_usd > 0).sum()) if len(tr) else 0
    losses = int((tr.pnl_usd < 0).sum()) if len(tr) else 0
    stats = {'signals':len(sg),'blocked_first4':int((sg.status=='blocked_first4_anchor').sum()) if len(sg) else 0,
             'orders_placed':int((sg.status=='limit_placed').sum()) if len(sg) else 0,
             'filled':len(tr),'unfilled_orders':int((od.status!='filled').sum()) if len(od) else 0,
             'TP':int((tr.exit_reason=='TP').sum()) if len(tr) else 0,
             'SL':int((tr.exit_reason=='SL').sum()) if len(tr) else 0,
             'EOD':int((tr.exit_reason=='END_OF_DATA').sum()) if len(tr) else 0,
             'wins':wins,'losses':losses,'win_rate':wins/len(tr) if len(tr) else 0.0,
             'gross_wins_usd':float(grosswin),'gross_losses_usd':float(grossloss),
             'net_usd':float(net),'profit_factor':float(pf),'max_closed_trade_equity_dd_usd':float(dd),
             'max_concurrent_positions':0,'peak_open_risk_model_usd':0.0}
    if len(tr):
        diffs = np.zeros(len(base.M1) + 1, dtype=int); riskdiff = np.zeros(len(base.M1) + 1, dtype=float)
        for _, r in tr.iterrows():
            a = int(r.entry_idx)
            b = int(np.searchsorted(base.M1.timestamp.values, np.datetime64(pd.Timestamp(r.exit_time)), side='left'))
            b = min(max(b, a), len(base.M1)-1)
            diffs[a] += 1; diffs[b+1] -= 1
            risk = float((r.sl-r.entry)*strat.CONTRACT_OZ)
            riskdiff[a] += risk; riskdiff[b+1] -= risk
        stats['max_concurrent_positions'] = int(np.cumsum(diffs[:-1]).max())
        stats['peak_open_risk_model_usd'] = float(np.cumsum(riskdiff[:-1]).max())
    return tr, sg, od, stats


def run_and_save(exclude_first4=False, out_dir=None):
    out = Path(out_dir) if out_dir else BASE_DIR / 'runs'
    out.mkdir(parents=True, exist_ok=True)
    tr, sg, od, stats = run_variant(exclude_first4)
    tag = 'D_no_first4' if exclude_first4 else 'D_baseline'
    tr.to_csv(out / f'{tag}_trades.csv', index=False)
    sg.to_csv(out / f'{tag}_signals.csv', index=False)
    od.to_csv(out / f'{tag}_orders.csv', index=False)
    pd.DataFrame([stats]).to_csv(out / f'{tag}_summary.csv', index=False)
    return tr, sg, od, stats

if __name__ == '__main__':
    for filtered in (False, True):
        _, _, _, s = run_and_save(filtered)
        print(('D_no_first4' if filtered else 'D_baseline'), s)
