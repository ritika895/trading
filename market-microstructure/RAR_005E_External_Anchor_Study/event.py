import numpy as np,pandas as pd,MetaTrader5 as mt,json,sys,hashlib,tempfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
# Scheduled BLS releases, Eastern -> UTC (EDT Sep/Oct, EST Nov).
EVENTS=[('2026-09-04',12,'employment'),('2026-09-10',12,'PPI'),('2026-09-11',12,'CPI'),('2026-10-02',12,'employment'),('2026-10-14',12,'CPI'),('2026-10-15',12,'PPI'),('2026-11-06',13,'employment'),('2026-11-10',13,'CPI'),('2026-11-13',13,'PPI')]
SYMS=['XAUUSD','EURUSD','GBPUSD','USDJPY']
def measure(t,b,a,T):
    def q(x):
        i=np.searchsorted(t,x,side='right')-1
        if i<0 or x-t[i]>2000:return np.nan
        return np.log((a[i]+b[i])/2)*1e4
    pre=q(T-1000); post=q(T+60000)
    ii=(t>=T)&(t<T+60000)
    sp=(a[ii]-b[ii])/((a[ii]+b[ii])/2)*1e4
    return abs(post-pre) if np.isfinite(pre+post) else None, float(np.median(sp)) if len(sp) else None
def main():
    assert mt.initialize()
    out=Path(tempfile.mkdtemp(prefix='INDIQUANT_ANCHOR_')); rows=[]
    try:
        for day,h,kind in EVENTS:
            T=datetime.fromisoformat(day).replace(hour=h,minute=30,tzinfo=timezone.utc)
            for s in SYMS:
                x=mt.copy_ticks_range(s,T-timedelta(hours=3,minutes=2),T+timedelta(hours=2,minutes=2),mt.COPY_TICKS_ALL)
                if x is None or not len(x): print('MISSING',day,s,flush=True);continue
                good=(x['bid']>0)&(x['ask']>=x['bid'])
                t,b,a=x['time_msc'][good],x['bid'][good],x['ask'][good]
                o=np.argsort(t,kind='stable');t,b,a=t[o],b[o],a[o]
                for offset in [-2,0,2]:
                    ts=int((T+timedelta(hours=offset)).timestamp()*1000)
                    r,sp=measure(t,b,a,ts);c,cs=measure(t,b,a,ts-3600000)
                    rows.append(dict(day=day,kind=kind,symbol=s,offset=offset,event_move=r,control_move=c,event_spread=sp,control_spread=cs))
                print(day,s,len(t),flush=True)
    finally: mt.shutdown()
    df=pd.DataFrame(rows);df.to_csv(out/'events.csv',index=False)
    result={'rows':rows,'summary':{},'path':str(out)}
    for offset in [-2,0,2]:
        g=df[df.offset==offset].dropna(subset=['event_move','control_move'])
        d=g.assign(diff=g.event_move-g.control_move).groupby('day')['diff'].median()
        result['summary'][str(offset)]={'pairs':len(g),'dates':len(d),'median_event_move':float(g.event_move.median()),'median_control_move':float(g.control_move.median()),'days_positive':int((d>0).sum()),'day_diffs':d.to_dict()}
    print('RESULT_JSON='+json.dumps(result,allow_nan=False),flush=True)
if __name__=='__main__':main()
