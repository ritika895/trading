import numpy as np, pandas as pd, json, sys, zipfile, hashlib
from pathlib import Path
def sigmoid(z): return 1/(1+np.exp(-np.clip(z,-35,35)))
def fit(X,y,w=None):
    X=np.column_stack([np.ones(len(X)),X]); y=np.asarray(y,float)
    w=np.ones(len(y)) if w is None else np.asarray(w,float)
    b=np.zeros(X.shape[1])
    for _ in range(30):
        p=sigmoid(X@b); reg=np.r_[0.,np.ones(X.shape[1]-1)]*.01
        h=X.T@((w*p*(1-p))[:,None]*X)+np.diag(reg)+np.eye(X.shape[1])*1e-7
        step=np.linalg.solve(h,X.T@(w*(y-p))-reg*b); b+=step
        if np.max(np.abs(step))<1e-7: break
    return b
def pred(X,b): return sigmoid(b[0]+X@b[1:])
def metrics(y,p):
    y=np.asarray(y,int); p=np.clip(p,1e-6,1-1e-6)
    ranks=pd.Series(p).rank().to_numpy(); n1=y.sum(); n0=len(y)-n1
    return {'n':len(y),'prevalence':float(y.mean()),'brier':float(np.mean((p-y)**2)), 'logloss':float(-np.mean(y*np.log(p)+(1-y)*np.log(1-p))), 'auc':float((ranks[y==1].sum()-n1*(n1+1)/2)/(n1*n0)) if n1*n0 else None}
def main(path):
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        msg=pd.read_csv(z.open(next(n for n in names if '_message_' in n)),header=None,names=['t','type','id','size','price','side'])
        book=pd.read_csv(z.open(next(n for n in names if '_orderbook_' in n)),header=None)
    assert len(msg)==len(book) and msg.t.is_monotonic_increasing
    t=msg.t.to_numpy(); g=np.arange(int(np.ceil(t[0])),int(np.floor(t[-1]))+1)
    ix=np.searchsorted(t,g,side='right')-1
    b=book.iloc[ix,2].to_numpy()/1e4; a=book.iloc[ix,0].to_numpy()/1e4
    m=np.log((a+b)/2)*1e4; sp=(a-b)/((a+b)/2)*1e4
    ad=book.iloc[ix,list(range(1,40,4))].sum(axis=1).to_numpy(); bd=book.iloc[ix,list(range(3,40,4))].sum(axis=1).to_numpy()
    imbalance=(bd-ad)/np.maximum(bd+ad,1)
    # Execution direction refers to resting order; aggressor is opposite.
    execution=msg.type.isin([4,5]).to_numpy()
    signed=np.where(execution,-msg.side.to_numpy()*msg['size'].to_numpy(),0)
    vol=np.where(execution,msg['size'].to_numpy(),0)
    canc=np.where(msg.type.isin([2,3]),msg['size'],0)
    adds=np.where(msg.type==1,msg['size'],0)
    def window(v):
        cs=np.r_[0,np.cumsum(v)]; l=np.searchsorted(t,g-10,side='right'); return cs[ix+1]-cs[l]
    flow=window(signed)/np.maximum(window(vol),1)
    cancellation=window(canc)/np.maximum(window(adds)+window(canc),1)
    # Scheduled non-overlapping 60-second horizon; 120 second spacing.
    # Last message at/before each sample; no quote from future.
    rows=[]
    for i in range(10,len(g)-60,120):
        if not (0<b[i]<=a[i] and 0<b[i+60]<=a[i+60]): continue
        if g[i]-t[ix[i]]>2 or g[i+60]-t[ix[i+60]]>2: continue
        y=m[i+60]-m[i]
        if abs(y)<=1e-8: continue
        rows.append(dict(time=int(g[i]),y=int(y>0),mid_move=m[i]-m[i-5],spread=sp[i],age=g[i]-t[ix[i]],imbalance=imbalance[i],flow=flow[i],cancel=cancellation[i],depth=np.log1p(ad[i]+bd[i])))
    f=pd.DataFrame(rows); tr=f[f.time<43200-60]; te=f[f.time>=43200]
    result={'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'messages':len(msg),'executions':int(execution.sum()),'type_counts':{str(k):int(v) for k,v in msg.type.value_counts().items()},'train_n':len(tr),'test_n':len(te),'scores':{}}
    for name,cols in [('quote',['mid_move','spread','age']),('rich',['mid_move','spread','age','imbalance','flow','cancel','depth'])]:
        mu=tr[cols].mean(); sd=tr[cols].std().replace(0,1); X=((tr[cols]-mu)/sd).clip(-10,10).to_numpy(); Z=((te[cols]-mu)/sd).clip(-10,10).to_numpy()
        result['scores'][name]=metrics(te.y,pred(Z,fit(X,tr.y)))
    result['scores']['constant']=metrics(te.y,np.repeat(tr.y.mean(),len(te)))
    print('RESULT_JSON='+json.dumps(result,allow_nan=False),flush=True)
if __name__=='__main__':main(Path(sys.argv[1]))
