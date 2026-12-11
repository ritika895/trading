import csv,gzip,json,math,sys,statistics
from pathlib import Path
from collections import defaultdict
from datetime import datetime,timezone,timedelta
D=Path(__file__).parent
sys.path.insert(0,str(Path.home()/'OneDrive'/'Desktop'/'INDIQUANT Adaptive 500'))
from terminal import jarvis as j
from terminal.jarvis_comparison import utc_open
def read_quotes(files):
    groups=defaultdict(list); bad=0; last=-1; total=0
    for f in sorted(files):
        with gzip.open(f,'rt',newline='') as z:
            for r in csv.DictReader(z):
                t=int(r['time_msc']); b=float(r['bid']); a=float(r['ask'])
                if t<last or not (math.isfinite(b) and math.isfinite(a) and 0<b<=a): bad+=1;continue
                last=t;total+=1
                groups[t//900000*900].append((t,b,a))
    return groups,total,bad
def run(files,output,start=None):
    g,total,bad=read_quotes(files)
    keys=sorted(g)
    bars=[]
    for k in keys:
        q=g[k]; b=[v[1] for v in q]
        bars.append(j.Candle(utc_open(k)+900,b[0],max(b),min(b),b[-1],len(q),statistics.mean((a-b)*100 for _,b,a in q)))
    profiles=j.features(bars)
    results={}
    def metric(trades):
        v=[t['price_bps'] for t in trades]; loss=-sum(x for x in v if x<0)
        return dict(n=len(v),price_pf=sum(x for x in v if x>0)/loss if loss else None,mean_bps=statistics.mean(v) if v else None,net_r=statistics.mean(t['net_r'] for t in trades) if v else None)
    for model in j.MODELS:
        trades=[]; rejected=defaultdict(int); i=96; pos=None; day=None; daily=0; count=0; equity=5000.
        while i+1<len(keys):
            k=keys[i+1]; q=g[k]; t=utc_open(k)
            if start is not None and t<start:i+=1;continue
            if day!=j.broker_day(t):day=j.broker_day(t);daily=0;count=0
            p=profiles[i]
            if not p or not p[model]:i+=1;continue
            if k-keys[i]!=900 or q[0][0]-k*1000>5000:rejected['entry_gap']+=1;i+=1;continue
            if daily< -20 or count>=5:rejected['daily_limit']+=1;i+=1;continue
            _,bid,ask=q[0]
            synthetic=j.Candle(t+900,bid,bid,bid,bid,0,(ask-bid)*100)
            plan=j.setup(model,bars[i],p,synthetic,equity,daily)
            if not plan:rejected['plan_filter']+=1;i+=1;continue
            side=plan['side']; reason=None; ex=None; stamp=None; last=i+1
            for z in range(i+1,min(i+13,len(keys))):
                last=z
                if z>i+1 and (keys[z]-keys[z-1]!=900 or j.broker_day(utc_open(keys[z]))!=day):
                    stamp,b,a=g[keys[z]][0];ex=b if side>0 else a;reason='next_quote_gap_or_day';break
                for stamp,b,a in g[keys[z]]:
                    ex=b if side>0 else a
                    if (ex-plan['stop'])*side<=0:reason='stop';break
                    if (ex-plan['target'])*side>=0:reason='target';break
                if reason:break
            if not reason and last<i+12:
                pos=dict(model=model,entry=plan['entry'],open_time=t,mark=ex);break
            reason=reason or 'timeout'
            pnl=(ex-plan['entry'])*side*plan['lots']*100-plan['cost']
            trades.append(dict(entry_time=t,exit_quote_raw_ms=stamp,entry=plan['entry'],exit=ex,side=side,reason=reason,price_bps=10000*(ex-plan['entry'])*side/plan['entry'],net_r=pnl/plan['risk']))
            equity+=pnl;daily+=pnl;count+=1;i=last+1
        results[model]=dict(**metric(trades),rejected=dict(rejected),trades=trades,open_position=pos)
    report=dict(ticks=total,invalid_or_out_of_order=bad,bars=len(bars),start_utc=bars[0].t-900 if bars else None,end_utc=bars[-1].t if bars else None,models=results,notes=['Broker wall clock mapping inherited from original V8; provenance checked separately.','Quote-side simulation, not actual fills. No market impact or queue modelling.','Tick-count bar volume differs from MT5 volume; first 96 bars are warmup.','Fixed original strategy, no threshold tuning.','Incomplete end trades remain open.'])
    tmp=output.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2));tmp.replace(output)
    print(json.dumps({k:({m:{a:b for a,b in v.items() if a!='trades'} for m,v in val.items()} if k=='models' else val) for k,val in report.items()},indent=2),flush=True)
    return report
if __name__=='__main__':
    root=Path.home()/'Documents'/'INDIQUANT-SSPE-Quote-Pilot-20261208'
    run(root.glob('*.gz'),D/'quote_replay_report.json')
