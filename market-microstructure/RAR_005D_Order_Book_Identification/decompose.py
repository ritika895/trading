import pandas as pd,numpy as np,zipfile,json,sys
from pathlib import Path
with zipfile.ZipFile(Path(sys.argv[1])) as z:
    msg=pd.read_csv(z.open(next(n for n in z.namelist() if '_message_' in n)),header=None,names=['t','type','id','size','price','side'])
    book=pd.read_csv(z.open(next(n for n in z.namelist() if '_orderbook_' in n)),header=None)
assert len(msg)==len(book) and msg.t.is_monotonic_increasing
mid=(book[0].to_numpy(dtype='int64')+book[2].to_numpy(dtype='int64'))
valid=(book[2]>0)&(book[0]>=book[2])&(book[0]<9999999999)
d=np.diff(mid); valid=valid.to_numpy()[1:]&valid.to_numpy()[:-1]
types=msg.type.to_numpy()[1:]; out={}
for k in sorted(set(types)):
    a=d[(types==k)&valid]
    out[str(k)]={'messages':len(a),'mid_changes':int(np.count_nonzero(a)),'abs_mid_change_units':int(np.abs(a).sum()),'signed_mid_change_units':int(a.sum())}
result={'types':out,'total_mid_changes':int(np.count_nonzero(d[valid])),'total_abs_mid_change_units':int(np.abs(d[valid]).sum()),'invalid_pairs':int((~valid).sum()),'units':'half of 0.0001 USD'}
assert sum(x['mid_changes'] for x in out.values())==result['total_mid_changes']
assert sum(x['abs_mid_change_units'] for x in out.values())==result['total_abs_mid_change_units']
print('RESULT_JSON='+json.dumps(result))
