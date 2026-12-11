import json,hashlib,csv,sys
from pathlib import Path
import numpy as np
D=Path(__file__).resolve().parent
R=D.parent/'INDIQUANT-V9-Research-010'
source=R/'replay010.py'
src=source.read_text(encoding='utf-8-sig')
def replace(a,b):
 global src
 assert src.count(a)==1,a
 src=src.replace(a,b)
replace('if __name__=="__main__":main()','')
replace('budget=min(CAP,max(0.,DAILY+daily),.005*cash)','''if MODE in ("risk","combined") and peak-cash>=LOCK:skip["locked"]+=1;continue
  budget=min(CAP,max(0.,DAILY+daily),.005*cash)
  if MODE in ("risk","combined") and peak-cash>=50:budget*=.5''')
replace('entry=float(quote(b[i],a[i],mult,slip,side,tick,True))','''if MODE in ("execution","combined"):
   j=int(np.searchsorted(t,ms-1000,side="left"))-1
   if j<0 or ms-int(t[j])>5000:skip["stale_context"]+=1;continue
   width=float(a[i]-b[i]);prior=float((a[j]+b[j])/2);mid=float((a[i]+b[i])/2)
   if width*mult>3*TRAIN_SPREAD[s]:skip["spread_guard"]+=1;continue
   if side*(mid-prior)<-2*max(width,tick):skip["adverse_move_proxy"]+=1;continue
  entry=float(quote(b[i],a[i],mult,slip,side,tick,True))''')
replace('p=float(path[-1]);equity=cash+path','''if MODE in ("risk","combined"):
   eq=cash+path; peaks=np.maximum.accumulate(np.r_[peak,eq])[1:]
   hits=np.flatnonzero(peaks-eq>=LOCK)
   if len(hits):
    h=int(hits[0]);path=path[:h+1];et=int(t[i+h]);ex=float(quote(b[i+h],a[i+h],mult,slip,side,tick,False));path[-1]=pnl(side,entry,ex,q,sp["contract"],sp["profit_currency"],q*FEE);reason="drawdown_lock";closed=True
  p=float(path[-1]);equity=cash+path''')
engine=D/'engine.py';engine.write_text(src+'\nMODE="control"\nTRAIN_SPREAD={}\nLOCK=150.\n',encoding='utf-8')
import engine as e
e.D=R
plan=json.loads((R/'acquisition.json').read_text())
q={};cs=[];cut=1796428800000
for s in e.SYMS:
 t,b,a,info=e.load(s,plan);q[s]=(t,b,a);cs+=e.signals(s,e.bars_from(t,b,a),t);e.TRAIN_SPREAD[s]=float(np.median((a-b)[t<cut]))
cs.sort(key=lambda x:(x['entry_ms'],e.SYMS.index(x['symbol']),e.MODELS.index(x['model'])))
results={};rows=[]
for mode in ('control','execution','risk','combined'):
 e.MODE=mode
 for p in e.PORTS:
  for sc in e.SCENARIOS:
   tr,m=e.replay(cs,q,plan['specs'],p,sc,cut,plan['end']*1000)
   k=f'{mode}/{p}/{sc}';results[k]=m;rows.extend(dict(variant=mode,**r) for r in tr)
   assert all(r['entry_ms']>=cut and r['signal_time']<=r['entry_time'] and r['planned_risk']<=25+1e-8 for r in tr)
   print(k,m['trades'],round(m['net_closed'],2),round(m['max_marked_dd'],2),flush=True)
out={'study':'V9 exploratory execution/risk overlay','source_sha':hashlib.sha256(source.read_bytes()).hexdigest(),'mode':'previously seen December quote data; no independent result','training_spread':e.TRAIN_SPREAD,'results':results,'limitations':['No true order flow or depth; adverse movement proxy only','Small reused sample; no statistical inference','Existing one-position rule unchanged; not cross-asset hedge','Existing replay assumptions retained; no live orders']}
(D/'report.json').write_text(json.dumps(out,indent=2,allow_nan=False))
if rows:
 with (D/'journal.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
