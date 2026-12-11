import pandas as pd
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score
from pathlib import Path
import json
p=Path(__file__).parent
d=pd.read_csv(p/'forex-reference/CSV_FILES/MT5_10M_EURUSD_Exchange_Rate_Dataset.csv')
d['Date']=pd.to_datetime(d.Date)
d=d.sort_values('Date').drop_duplicates('Date').reset_index(drop=True)
c=d.Close
valid=d.Date.diff().eq(pd.Timedelta(minutes=10)).rolling(60).sum().eq(60)
atr=pd.concat([d.High-d.Low,(d.High-c.shift()).abs(),(d.Low-c.shift()).abs()],axis=1).max(axis=1).rolling(14).mean()
x=pd.DataFrame({'r1':c.pct_change(),'r3':c.pct_change(3),'r12':c.pct_change(12),'trend':(c.ewm(span=20).mean()-c.ewm(span=50).mean())/atr,'body':(c-d.Open)/atr,'range':(d.High-d.Low)/atr,'vol':d.Volume/d.Volume.rolling(20).mean(),'atr':atr/c,'spread':d.Spread*0.00001/atr})
# First-touch labels, next-bar open, conservative same-bar collision.
o=d.Open.shift(-1).to_numpy(); a=atr.to_numpy(); h=d.High.to_numpy(); l=d.Low.to_numpy(); n=len(d)
cost=d.Spread.shift(-1).to_numpy()*0.00001
labels=np.zeros(n,dtype=int); outcomes=np.zeros((n,2)); eligible=valid.to_numpy().copy()
for i in range(n-13):
 if not eligible[i] or not np.isfinite(a[i]) or a[i]<=0 or not np.isfinite(cost[i]): continue
 if (d.Date.iloc[i+12]-d.Date.iloc[i]).total_seconds()!=7200: eligible[i]=False; continue
 for k,side in enumerate((1,-1)):
  entry=o[i]+cost[i]*side/2; sl=entry-side*a[i]; tp=entry+side*2*a[i]
  result=0
  for j in range(i+1,i+13):
   stop=(l[j]<=sl if side==1 else h[j]>=sl); target=(h[j]>=tp if side==1 else l[j]<=tp)
   if stop: result=-1; break
   if target: result=2; break
  else: result=side*(c.iloc[i+12]-entry)/a[i]
  outcomes[i,k]=result-cost[i]/a[i]/2
 if outcomes[i,0]>1.5: labels[i]=1
 elif outcomes[i,1]>1.5: labels[i]=2
eligible[-13:]=False
mask=eligible & np.isfinite(x).all(axis=1).to_numpy()
reports=[]
for year in (2023,2024,2025):
 start=pd.Timestamp(f'{year}-01-01'); end=pd.Timestamp(f'{year+1}-01-01')
 train=mask & (d.Date<start-pd.Timedelta(days=1)); test=mask & (d.Date>=start)&(d.Date<end)
 m=HistGradientBoostingClassifier(max_iter=60,max_leaf_nodes=15,random_state=42)
 m.fit(x[train],labels[train]); pr=m.predict_proba(x[test]); inds=np.flatnonzero(test)
 trades=[]; last=-1; day=None; pnl=0; count=0
 for j,i in enumerate(inds):
  dt=d.Date.iloc[i].date()
  if dt!=day: day=dt; pnl=0; count=0
  if i<=last or count>=5 or pnl-25 < -45: continue
  k=int(np.argmax(pr[j,1:]))+1
  if pr[j,k]<0.55: continue
  r=float(outcomes[i,k-1]*25); trades.append(r); pnl+=r; count+=1; last=i+12
 v=np.array(trades); report={'year':year,'train_rows':int(train.sum()),'test_rows':int(test.sum()),'balanced_accuracy':float(balanced_accuracy_score(labels[test],m.predict(x[test]))),'trades':len(v),'net_usd_proxy':float(v.sum()),'mean_usd_proxy':float(v.mean()) if len(v) else None}
 reports.append(report); print(report,flush=True)
(p/'research_results.json').write_text(json.dumps(reports,indent=2))
