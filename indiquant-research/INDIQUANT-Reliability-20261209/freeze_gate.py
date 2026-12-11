import csv,json,statistics,bisect
from pathlib import Path
from datetime import datetime,timedelta,timezone
from causal_reliability import metrics,eligible,regime
D=Path(__file__).parent; root=Path.home()/'Documents'/'Jarvis_Institutional'
plan=json.loads((D/'forward_7day'/'plan.json').read_text())
cut=datetime.fromtimestamp(plan['start'],timezone.utc)
bars=list(csv.DictReader((root/'mechanics_XAUUSD.csv').open(encoding='utf-8-sig')))
times=[datetime.fromisoformat(b['timestamp']) for b in bars];closes=[float(b['close']) for b in bars]
rows=[]
for z in csv.DictReader((D/'causal_spread_trades.csv').open()):
 e=datetime.fromisoformat(z['entry_time']);x=datetime.fromisoformat(z['exit_time'])+timedelta(minutes=15)
 if not cut-timedelta(days=180)<=e or x>cut:continue
 a=float(z['entry']);b=float(z['exit']);sign=1 if z['direction']=='LONG' else -1
 rows.append(dict(model=z['model'],entry=e,exit=x,price=10000*sign*(b-a)/a,r=float(z['pnl'])/float(z['planned_risk']),regime=regime(closes[:bisect.bisect_left(times,e)])))
models={}
for m in ('accept','failed','rotation'):
 r=[z for z in rows if z['model']==m];overall=metrics(r)
 regimes={}
 for g in ('trend_highvol','trend_normal','range_highvol','range_normal'):
  score=metrics([z for z in r if z['regime']==g]);regimes[g]=dict(**score,eligible=eligible(overall) and eligible(score))
 models[m]=dict(overall=overall,eligible=eligible(overall),regimes=regimes)
report=dict(frozen_at=cut.isoformat(),training_rows=len(rows),models=models,policy='30 trades, 20 days, price PF > 1, lower 95% price expectancy > 0, net R expectancy > 0; both model and regime must pass. No forward threshold tuning.')
p=D/'forward_7day'/'frozen_gate.json'
if p.exists():raise RuntimeError('Gate already frozen')
p.write_text(json.dumps(report,indent=2))
print(json.dumps({m:dict(overall=v['eligible'],regimes={g:x['eligible'] for g,x in v['regimes'].items()}) for m,v in models.items()},indent=2))
