import pathlib,tempfile,urllib.request,concurrent.futures,json,subprocess,sys
dates=['2023-11-01','2024-05-01','2024-10-01','2025-04-01','2025-07-01']
root=pathlib.Path(tempfile.mkdtemp(prefix='INDIQUANT_RAR005G_'))
(root/'measure.py').write_bytes(pathlib.Path(__file__).with_name('measure.py').read_bytes())
def get(task):
 d,k=task; p=root/d;p.mkdir(exist_ok=True)
 f=p/(k+'.csv.gz');u='https://datasets.tardis.dev/v1/binance/'+k+'/'+d.replace('-','/')+'/PAXGUSDT.csv.gz'
 try:
  with urllib.request.urlopen(u,timeout=60) as r,open(f,'wb') as w:
   while True:
    b=r.read(1024*1024)
    if not b:break
    w.write(b)
  print('DOWNLOAD',d,k,f.stat().st_size,flush=True);return d,k,True
 except Exception as e: print('ERROR',d,k,repr(e),flush=True);return d,k,False
with concurrent.futures.ThreadPoolExecutor(4) as e: statuses=list(e.map(get,[(d,k) for d in dates for k in ['trades','book_snapshot_5']]))
res={}
for d in dates:
 if not all(ok for day,k,ok in statuses if day==d):continue
 try:
  r=subprocess.run([sys.executable,str(root/'measure.py'),str(root/d),d+'T14:00:00Z'],capture_output=True,text=True,check=True)
  res[d]=json.loads(r.stdout.split('RESULT_JSON=')[1])
 except Exception as e: print('MEASURE_ERROR',d,str(e),getattr(e,'stderr',''),flush=True)
print('RESULT_JSON='+json.dumps({'root':str(root),'results':res,'statuses':statuses}),flush=True)
