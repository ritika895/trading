import pandas as pd, numpy as np, json,hashlib,sys
from pathlib import Path
p=Path(sys.argv[1]); B=pd.read_csv(p/'book_snapshot_5.csv.gz'); T=pd.read_csv(p/'trades.csv.gz')
# arrival clock for as-of observations; UTC microseconds, no future snapshots
B=B.sort_values('local_timestamp',kind='stable');T=T.sort_values('local_timestamp',kind='stable')
bt=B.local_timestamp.to_numpy(); tt=T.local_timestamp.to_numpy()
a=B['asks[0].price'].to_numpy(); b=B['bids[0].price'].to_numpy()
ad=B[[f'asks[{i}].amount' for i in range(5)]].sum(axis=1).to_numpy();bd=B[[f'bids[{i}].amount' for i in range(5)]].sum(axis=1).to_numpy()
m=np.log((a+b)/2)*1e4; sp=(a-b)/((a+b)/2)*1e4; dep=ad+bd
def ix(t):
 i=np.searchsorted(bt,t,side='right')-1
 return i if i>=0 and t-bt[i]<=2e6 else None
def window(t):
 i,j=ix(t-1000000),ix(t+60000000)
 pre=(bt>=t-60000000)&(bt<t); post=(bt>=t)&(bt<t+10000000); trades=(tt>=t)&(tt<t+10000000)
 x=T.loc[trades]; vol=x.amount.sum()
 if not pre.any() or not post.any(): return None
 return {'abs_move_bps':float(abs(m[j]-m[i])) if i is not None and j is not None else None,'spread_ratio':float(np.median(sp[post])/np.median(sp[pre])) if np.median(sp[pre])>0 else None,'depth_ratio':float(np.median(dep[post])/np.median(dep[pre])),'trade_volume_10s':float(vol),'signed_trade_volume_10s':float((x.amount*np.where(x.side=='buy',1,-1)).sum())}
# JOLTS scheduled 10AM Eastern, Sep 1 = 14 UTC
base=int(pd.Timestamp(sys.argv[2]).timestamp()*1e6)
rows=[]
for k in range(-120,121,15):
 r=window(base+k*60*1000000)
 if r is not None:rows.append({'minutes_from_event':k,**r})
out={'book_rows':len(B),'trade_rows':len(T),'book_timestamp_range':[int(bt[0]),int(bt[-1])],'trade_timestamp_range':[int(tt[0]),int(tt[-1])],'sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in p.glob('*.gz')},'rows':rows}
print('RESULT_JSON='+json.dumps(out,allow_nan=False),flush=True)
