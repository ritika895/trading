import csv,math
from pathlib import Path
from datetime import datetime
root=Path.home()/'Documents'/'Jarvis_Institutional'
out=Path(__file__).parent
bars=list(csv.DictReader((root/'mechanics_XAUUSD.csv').open(encoding='utf-8-sig')))
for a in bars:
 a['time']=datetime.fromisoformat(a['timestamp'])
 for k in ('open','high','low','close','spread','val','vah','poc','range_high','range_low'):
  a[k]=float(a[k]) if a[k] else float('nan')
def replay(lag):
 rows=[]; cut=int(len(bars)*.7); tick=.01
 for model in ('accept','failed','rotation'):
  for split,start,end in [('development',100,cut),('holdout',cut,len(bars)-1)]:
   i=start;day=None;daily=0;n=0;equity=5000.
   while i<end-1:
    a,b=bars[i:i+2];t=b['time']
    if t.date()!=day: day=t.date();daily=0;n=0
    sign=1 if a[model+'_long']=='True' else -1 if a[model+'_short']=='True' else 0
    if not sign or n>=5 or daily-25< -45:i+=1;continue
    spread=max(tick,bars[i+1-lag]['spread']*tick)
    entry=b['open']+(spread if sign>0 else 0)
    lo=a['vah'] if model=='accept' else a['val'];hi=a['val'] if model=='accept' else a['vah']
    stop=math.floor((min(a['low'],lo)-tick)/tick)*tick if sign>0 else math.ceil((max(a['high'],hi)+tick)/tick)*tick
    if sign*(entry-stop)<=0 or stop<=0 or spread>abs(entry-stop)*.15:i+=1;continue
    unit=(abs(entry-stop)+.03)*100+8
    q=math.floor(min(25,45+daily)/unit*100+1e-9)/100;risk=q*unit
    if q<.01:i+=1;continue
    cost=q*11
    target=a['range_high' if sign>0 else 'range_low'] if model=='accept' else a['poc' if model=='rotation' else 'vah' if sign>0 else 'val']
    target=round(target/tick)*tick
    if sign*(target-entry)*q*100-cost<2*risk or q*100*entry/10>equity:i+=1;continue
    j=i+1;ex=entry
    for k in range(i+1,min(i+13,end)):
     z=bars[k];j=k;adj=spread if sign<0 else 0
     if z['time'].date()!=day:j=k-1;ex=bars[j]['close']+adj;break
     lo=z['low']+adj;hi=z['high']+adj;op=z['open']+adj
     if lo<=stop if sign>0 else hi>=stop:ex=min(stop,op) if sign>0 else max(stop,op);break
     if hi>=target if sign>0 else lo<=target:ex=target;break
     ex=z['close']+adj
    pnl=sign*(ex-entry)*q*100-cost;equity+=pnl;daily+=pnl;n+=1
    rows.append(dict(symbol='XAUUSD',model=model,split=split,entry_time=str(t),exit_time=str(bars[j]['time']),entry=entry,exit=ex,pnl=pnl,planned_risk=risk,direction='LONG' if sign>0 else 'SHORT'))
    i=j+1
 return rows
base=replay(0)
ref=[r for r in csv.DictReader((root/'mechanics_trades.csv').open(encoding='utf-8-sig')) if r['symbol']=='XAUUSD']
assert len(base)==len(ref),(len(base),len(ref))
assert all(a['entry_time']==b['entry_time'] and a['exit_time']==b['exit_time'] and abs(a['pnl']-float(b['pnl']))<1e-7 for a,b in zip(base,ref)), 'parity mismatch'
print('exact archived trade parity',len(base))
rows=replay(1)
with (out/'causal_spread_trades.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print('lagged spread trade count',len(rows))
