import csv,json,math,random,statistics,os,bisect
from pathlib import Path
from datetime import datetime,timedelta,timezone
ROOT=Path.home()/'Documents'/'Jarvis_Institutional'
OUT=Path(__file__).parent
MODELS=('accept','failed','rotation')
def dt(s): return datetime.fromisoformat(s)
def pf(v):
    loss=-sum(x for x in v if x<0)
    return sum(x for x in v if x>0)/loss if loss else None
def metrics(rows):
    v=[r['price'] for r in rows]; rr=[r['r'] for r in rows]
    groups={}
    for r in rows: groups.setdefault(r['entry'].date(),[]).append(r['price'])
    rng=random.Random(42); blocks=list(groups.values()); boot=[]
    if blocks:
        for _ in range(500):
            vals=[x for b in rng.choices(blocks,k=len(blocks)) for x in b]
            boot.append(statistics.mean(vals))
    return dict(n=len(v),price_pf=pf(v),price_expectancy_bps=statistics.mean(v) if v else None,net_r_expectancy=statistics.mean(rr) if rr else None,lower95_bps=sorted(boot)[int(.025*len(boot))] if boot else None,days=len(blocks))
def eligible(m):
    return m['n']>=30 and m['days']>=20 and m['price_pf'] is not None and m['price_pf']>1 and m['lower95_bps']>0 and m['net_r_expectancy']>0
def regime(closes):
    if len(closes)<97: return 'unknown'
    w=closes[-97:]; moves=[abs(b-a) for a,b in zip(w,w[1:])]
    er=abs(w[-1]-w[0])/sum(moves) if sum(moves) else 0
    return ('trend' if er>=.3 else 'range')+('_highvol' if statistics.mean(moves[-20:])>1.5*statistics.mean(moves) else '_normal')
def main():
    bars=list(csv.DictReader((ROOT/'mechanics_XAUUSD.csv').open(encoding='utf-8-sig')))
    times=[dt(b['timestamp']) for b in bars]; closes=[float(b['close']) for b in bars]
    assert all(a<b for a,b in zip(times,times[1:]))
    rows=[]
    for z in csv.DictReader((OUT/'causal_spread_trades.csv').open(encoding='utf-8-sig')):
        if z['symbol']!='XAUUSD': continue
        e=dt(z['entry_time']); x=dt(z['exit_time'])+timedelta(minutes=15)
        i=bisect.bisect_left(times,e)
        assert i<len(times) and times[i]==e and x>e
        a=float(z['entry']); b=float(z['exit']); sign=1 if z['direction']=='LONG' else -1
        rows.append(dict(model=z['model'],entry=e,exit=x,price=10000*sign*(b-a)/a,r=float(z['pnl'])/float(z['planned_risk']),regime=regime(closes[:i]),split=z['split']))
    rows.sort(key=lambda r:r['entry'])
    cut=min(r['entry'] for r in rows if r['split']=='holdout')
    folds=[]; selected=[]; baseline=[]; t=cut
    while t<=rows[-1]['entry']:
        end=t+timedelta(days=30)
        prior=[r for r in rows if t-timedelta(days=180)<=r['entry'] and r['exit']<=t]
        test=[r for r in rows if t<=r['entry']<end]
        scores={m:metrics([r for r in prior if r['model']==m]) for m in MODELS}
        reg_scores={m+'|'+g:metrics([r for r in prior if r['model']==m and r['regime']==g]) for m in MODELS for g in ('trend_highvol','trend_normal','range_highvol','range_normal')}
        allow=[r for r in test if eligible(scores[r['model']]) and eligible(reg_scores.get(r['model']+'|'+r['regime'],dict(n=0)))]
        assert all(r['exit']<=t for r in prior)
        selected.extend(allow); baseline.extend(test)
        folds.append(dict(start=t.isoformat(),end=end.isoformat(),scores=scores,regime_scores=reg_scores,baseline=metrics(test),selected=metrics(allow)))
        t=end
    assert pf([2,-1])==2 and pf([2]) is None and not eligible(metrics([]))
    assert regime([1]*97)=='range_normal'
    report=dict(archive_bars=len(bars),archive_start=times[0].isoformat(),archive_end=times[-1].isoformat(),trades=len(rows),holdout_start=cut.isoformat(),folds=folds,baseline=metrics(baseline),selected=metrics(selected),latest={m:metrics([r for r in rows if r['model']==m and r['exit']<=times[-1]+timedelta(minutes=15)][-50:]) for m in MODELS},limitations=['Existing archive trades are counterfactual, not live fills.','Price PF uses signed entry-to-exit basis points before explicit commission, net R uses recorded costs.','Day-cluster bootstrap is exploratory; serial dependence across days remains.','Previously inspected holdout is retrospective, not untouched.','Fold scores use fixed 180-day history; selected subset does not resimulate portfolio sizing or daily limits.'])
    (OUT/'causal_spread_report.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps({k:v for k,v in report.items() if k!='folds'},indent=2)); print('folds',len(folds))
if __name__=='__main__':main()
