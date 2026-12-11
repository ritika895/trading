import csv,json,math,hashlib,statistics as st,html
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
D=Path(__file__).resolve().parent
SYMS=("XAUUSD","EURUSD","GBPUSD","USDJPY")
MODELS=("accept","failed","rotation")
PORTS={"A":MODELS,"B":("accept","rotation")}
SCENARIOS={"base":(1,0),"stress_2x":(2,1),"stress_5x":(5,3)}
START=5000.;CAP=25.;DAILY=45.;MAX_ENTRIES=5;FEE=8.;BAR=900000
STEPS={"XAUUSD":1.,"EURUSD":.0005,"GBPUSD":.0005,"USDJPY":.05}
def utc(ms):return datetime.fromtimestamp(ms/1000,timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(s,plan):
 files=sorted((D/"quotes").glob(s+"_*.npz"),key=lambda p:int(p.stem.split("_")[1]))
 arr=[];invalid=raw=empty=0;coverage=[]
 for f in files:
  with np.load(f) as z:
   t=z["t"];b=z["b"];a=z["a"];raw+=int(z["raw_count"]);invalid+=int(z["invalid_or_boundary"]);empty+=not len(t)
   if len(t):arr.append((t,b,a))
   coverage.append({"file":f.name,"ticks":len(t),"sha256":sha(f)})
 if not arr:raise RuntimeError("No quotes "+s)
 t,b,a=(np.concatenate([x[i] for x in arr]) for i in range(3))
 assert np.all(np.diff(t)>=0) and np.all((b>0)&(a>=b))
 assert int(t[0])>=plan["start"]*1000 and int(t[-1])<plan["end"]*1000
 gaps=np.diff(t)
 return t,b,a,{"ticks":len(t),"raw_count":raw,"invalid_or_boundary":invalid,"empty_files":empty,"first":utc(int(t[0])),"last":utc(int(t[-1])),"max_quote_gap_seconds":float(gaps.max())/1000,"gaps_over_60s":int((gaps>60000).sum()),"spread_p50":float(np.median(a-b)),"spread_p95":float(np.quantile(a-b,.95)),"spread_p99":float(np.quantile(a-b,.99)),"files":coverage}
def bars_from(t,b,a):
 k=t//BAR*BAR;ii=np.r_[0,np.flatnonzero(np.diff(k))+1];jj=np.r_[ii[1:],len(t)]
 return [{"k":int(k[i]),"i":int(i),"j":int(j),"o":float(b[i]),"h":float(np.max(b[i:j])),"l":float(np.min(b[i:j])),"c":float(b[j-1]),"v":int(j-i)} for i,j in zip(ii,jj)]
def profile(bars,step):
 typ=np.array([(x["h"]+x["l"]+x["c"])/3 for x in bars]);v=np.array([x["v"] for x in bars],dtype=float)
 bins=np.rint(typ/step).astype(int);p=np.bincount(bins-bins.min(),weights=v);i=int(p.argmax());l=r=i;tot=float(p.sum());val=float(p[i])
 while val<.7*tot and (l>0 or r<len(p)-1):
  a=p[l-1] if l>0 else -1;b=p[r+1] if r<len(p)-1 else -1
  if a>=b:l-=1;val+=p[l]
  else:r+=1;val+=p[r]
 return (float((i+bins.min())*step),float((l+bins.min())*step),float((r+bins.min())*step),float(np.average(typ,weights=v)),max(x["h"] for x in bars),min(x["l"] for x in bars))
def signals(s,bs,t):
 result=[];prev=None;step=STEPS[s]
 for i in range(96,len(bs)-1):
  x=bs[i];n=bs[i+1];p=profile(bs[i-96:i],step);poc,val,vah,vwap,hi,lo=p
  vr=x["v"]/st.median(b["v"] for b in bs[i-20:i])
  if prev is not None and n["k"]-x["k"]==BAR and t[n["i"]]-n["k"]<=5000:
   old=bs[i-1];_,ov,oh,_,_,_=prev
   checks={
    "accept":(old["c"]>oh and x["c"]>vah and x["c"]>vwap and vr>=1.2 and x["c"]>x["o"],old["c"]<ov and x["c"]<val and x["c"]<vwap and vr>=1.2 and x["c"]<x["o"]),
    "failed":(x["l"]<val and val<x["c"]<poc and x["c"]>x["o"] and vr>=1.2,x["h"]>vah and poc<x["c"]<vah and x["c"]<x["o"] and vr>=1.2),
    "rotation":(vah-val>4*step and val<=x["l"]<=val+step and x["o"]<x["c"]<poc and vr<1.2,vah-val>4*step and vah-step<=x["h"]<=vah and poc<x["c"]<x["o"] and vr<1.2)}
   for m,(long,short) in checks.items():
    side=1 if long else -1 if short else 0
    if side:result.append({"symbol":s,"model":m,"side":side,"signal_ms":x["k"]+BAR,"entry_ms":int(t[n["i"]]),"idx":n["i"],"sig_low":x["l"],"sig_high":x["h"],"poc":poc,"val":val,"vah":vah,"hi":hi,"lo":lo})
  prev=p
 return result
def quote(b,a,mult,slip,side,tick,entry):
 mid=(a+b)/2;half=(a-b)*mult/2
 return mid+side*(half+slip*tick) if entry else mid-side*(half+slip*tick)
def pnl(side,entry,exit,q,contract,ccy,fee):
 return side*(exit-entry)*q*contract/(exit if ccy=="JPY" else 1)-fee
def scenario_path(t,b,a,idx,side,entry,stop,target,q,sp,mult,slip,day_end,deadline,limit_cash):
 # Every quote is executable-side, with hypothetical adverse slip. No future bar used for entry.
 tick=sp["tick"];contract=sp["contract"];ccy=sp["profit_currency"];fee=q*FEE
 j=min(len(t),int(np.searchsorted(t,min(day_end,deadline),side="left"))+1)
 x=quote(b[idx:j],a[idx:j],mult,slip,side,tick,False)
 ts=t[idx:j];v=pnl(side,entry,x,q,contract,ccy,fee)
 stopmask=(x-stop)*side<=0;targetmask=(x-target)*side>=0
 gap=np.r_[False,np.diff(ts)>60000];timeout=ts>=deadline;boundary=ts>=day_end;daily=v<=limit_cash
 hit=stopmask|targetmask|gap|timeout|boundary|daily
 inds=np.flatnonzero(hit)
 if len(inds):
  u=int(inds[0])
  if stopmask[u]:reason="stop_gap" if (x[u]-stop)*side<-tick*1.01 or gap[u] else "stop"
  elif daily[u]:reason="daily_loss_guard"
  elif gap[u]:reason="quote_gap_exit"
  elif boundary[u]:reason="day_boundary"
  elif timeout[u]:reason="timeout"
  else:reason="target"
  ex=float(target if reason=="target" else x[u]);closed=True
 else:u=len(x)-1;reason="open_at_data_end";ex=float(x[u]);closed=False
 path=v[:u+1].copy()
 if reason=="target":path[-1]=pnl(side,entry,ex,q,contract,ccy,fee)
 return int(ts[u]),ex,reason,closed,path
def replay(candidates,quotes,spec,port,scenario,start=None,end=None):
 mult,slip=SCENARIOS[scenario];cash=peak=START;maxdd=0.;closedpeak=START;closeddd=0.;busy=-1;day=None;daily=0.;count=0;trades=[];skip=Counter();marks=[];open_trade=None
 for c in candidates:
  if c["model"] not in PORTS[port]:continue
  ms=c["entry_ms"]
  if start is not None and ms<start:continue
  if end is not None and ms>=end:continue
  if ms<=busy:skip["portfolio_overlap"]+=1;continue
  curr=ms//86400000
  if curr!=day:day=curr;daily=0.;count=0
  if MODE in ("risk","combined") and peak-cash>=LOCK:skip["locked"]+=1;continue
  budget=min(CAP,max(0.,DAILY+daily),.005*cash)
  if MODE in ("risk","combined") and peak-cash>=50:budget*=.5
  if budget<=0 or count>=MAX_ENTRIES:skip["daily_budget"]+=1;continue
  s=c["symbol"];t,b,a=quotes[s];i=c["idx"];sp=spec[s];tick=sp["tick"];side=c["side"];m=c["model"]
  if MODE in ("execution","combined"):
   j=int(np.searchsorted(t,ms-1000,side="left"))-1
   if j<0 or ms-int(t[j])>5000:skip["stale_context"]+=1;continue
   width=float(a[i]-b[i]);prior=float((a[j]+b[j])/2);mid=float((a[i]+b[i])/2)
   if width*mult>3*TRAIN_SPREAD[s]:skip["spread_guard"]+=1;continue
   if side*(mid-prior)<-2*max(width,tick):skip["adverse_move_proxy"]+=1;continue
  entry=float(quote(b[i],a[i],mult,slip,side,tick,True))
  low,high=(c["vah"],c["val"]) if m=="accept" else (c["val"],c["vah"])
  stop=math.floor((min(c["sig_low"],low)-tick)/tick)*tick if side>0 else math.ceil((max(c["sig_high"],high)+tick)/tick)*tick
  target=c["hi" if side>0 else "lo"] if m=="accept" else c["poc"] if m=="rotation" else c["vah"] if side>0 else c["val"]
  target=round(target/tick)*tick
  if side*(entry-stop)<=0 or stop<=0 or (a[i]-b[i])*mult>abs(entry-stop)*.15:skip["spread_stop"]+=1;continue
  # Risk at assumed adverse stop fill; gap slippage may still exceed budget.
  stopfill=stop-side*slip*tick
  per=-pnl(side,entry,stopfill,1,sp["contract"],sp["profit_currency"],FEE)
  if per<=0:skip["invalid_risk"]+=1;continue
  q=round(math.floor(budget/per/sp["lot_step"]+1e-9)*sp["lot_step"],8);risk=q*per
  if q<sp["min_lot"]:skip["minimum_lot"]+=1;continue
  reward=pnl(side,entry,target,q,sp["contract"],sp["profit_currency"],q*FEE)
  leverage=10 if s=="XAUUSD" else 30
  notional=q*sp["contract"]*(entry if s!="USDJPY" else 1)
  if reward<2*risk or notional/leverage>cash:skip["reward_margin"]+=1;continue
  et,ex,reason,closed,path=scenario_path(t,b,a,i,side,entry,stop,target,q,sp,mult,slip,(day+1)*86400000,ms+3*3600000,-DAILY-daily)
  if MODE in ("risk","combined"):
   eq=cash+path; peaks=np.maximum.accumulate(np.r_[peak,eq])[1:]
   hits=np.flatnonzero(peaks-eq>=LOCK)
   if len(hits):
    h=int(hits[0]);path=path[:h+1];et=int(t[i+h]);ex=float(quote(b[i+h],a[i+h],mult,slip,side,tick,False));path[-1]=pnl(side,entry,ex,q,sp["contract"],sp["profit_currency"],q*FEE);reason="drawdown_lock";closed=True
  p=float(path[-1]);equity=cash+path
  running=np.maximum.accumulate(np.r_[peak,equity])[1:];maxdd=max(maxdd,float(np.max(running-equity)));peak=max(peak,float(np.max(equity)))
  rec=dict(portfolio=port,scenario=scenario,symbol=s,model=m,side=side,signal_time=utc(c["signal_ms"]),entry_time=utc(ms),exit_time=utc(et),entry_ms=ms,exit_ms=et,entry=entry,stop=stop,target=target,exit=ex,lots=q,planned_risk=risk,pnl=p,R=p/risk,MAE_R=float(np.min(path))/risk,MFE_R=float(np.max(path))/risk,reason=reason,closed=closed,marked_equity=cash+p,marked_drawdown=maxdd)
  assert et>=ms and ms>=c["signal_ms"] and risk<=CAP+1e-8
  if not closed:open_trade=rec;busy=10**30;break
  trades.append(rec);cash+=p;daily+=p;count+=1;busy=et;closedpeak=max(closedpeak,cash);closeddd=max(closeddd,closedpeak-cash)
  marks.append((utc(et),cash,maxdd))
 v=[x["R"] for x in trades];pp=[x["pnl"] for x in trades];loss=-sum(x for x in pp if x<0)
 return trades,{"trades":len(v),"days":len(set(x["entry_time"][:10] for x in trades)),"net_closed":sum(pp),"equity_marked":cash+(open_trade["pnl"] if open_trade else 0),"pf":sum(x for x in pp if x>0)/loss if loss else None,"mean_R":st.mean(v) if v else None,"max_marked_dd":maxdd,"max_closed_dd":closeddd,"worst_R":min(v) if v else None,"ES_5pct_R":st.mean(sorted(v)[:max(1,math.ceil(.05*len(v)))]) if v else None,"loss_beyond_1R":sum(x< -1.0000001 for x in v),"gap_exits":sum("gap" in x["reason"] for x in trades),"worst_MAE_R":min((x["MAE_R"] for x in trades),default=None),"best_MFE_R":max((x["MFE_R"] for x in trades),default=None),"open":open_trade,"skipped":dict(skip),"by_symbol":dict(Counter(x["symbol"] for x in trades))}
def main():
 plan=json.loads((D/"acquisition.json").read_text());q={};coverage={};candidates=[]
 for s in SYMS:
  t,b,a,c=load(s,plan);q[s]=(t,b,a);bs=bars_from(t,b,a);sig=signals(s,bs,t);candidates.extend(sig);c.update(bars=len(bs),signals=len(sig));coverage[s]=c
 candidates.sort(key=lambda x:(x["entry_ms"],SYMS.index(x["symbol"]),MODELS.index(x["model"])))
 summary={};allrows=[]
 for p in PORTS:
  for sc in SCENARIOS:
   tr,m=replay(candidates,q,plan["specs"],p,sc);summary[p+"/"+sc]=m;allrows.extend(tr);print(p,sc,m["trades"],round(m["net_closed"],2),round(m["max_marked_dd"],2),flush=True)
  # Independent instrument diagnostics; not pooled performance.
 for s in SYMS:
  for p in PORTS:
   tr,m=replay([x for x in candidates if x["symbol"]==s],q,plan["specs"],p,"base");summary[s+"/"+p]=m
 with (D/"trade_journal.csv").open("w",newline="",encoding="utf-8") as f:
  w=csv.DictWriter(f,fieldnames=list(allrows[0]) if allrows else ["portfolio"]);w.writeheader();w.writerows(allrows)
 result={"study":"010","mode":"read-only demo historical tick simulation","capital":START,"acquisition":plan,"coverage":coverage,"variants":PORTS,"scenarios":SCENARIOS,"rules":{"risk_cap":CAP,"daily_loss_budget":DAILY,"one_position_across_symbols":True,"commission_usd_per_lot_round_trip":FEE,"max_entries_per_utc_day":MAX_ENTRIES,"max_hold_hours":3,"quote_gap_seconds":60,"signals":"Original auction logic on causal prior 96 quote-constructed bid bars; tick count volume proxy."},"limitations":["Historical data not independent prospective evidence; sample is short.","Quote-side fills are simulated, not actual broker execution. Target fills assume crossing and no queue delay.","Historical timezone mapping inferred from verified current offset; no DST crossing in sampled December.","Fee is a research assumption, not verified commission schedule; JPY conversion uses USDJPY exit-side proxy.","Gap exit occurs on next available quote; realized loss can exceed budget.","One shared position is a conservative experimental portfolio, not equivalence to V8 runtime.","No order API calls; no live orders."],"results":summary}
 (D/"report010.json").write_text(json.dumps(result,indent=2,allow_nan=False))
 def fmt(x):return "N/A" if x is None else f"{x:.3f}" if isinstance(x,float) else str(x)
 columns=["trades","days","net_closed","pf","mean_R","max_marked_dd","max_closed_dd","worst_R","ES_5pct_R","loss_beyond_1R"]
 h="<html><meta charset=utf-8><title>INDIQUANT V9 Research 010</title><style>body{background:#111923;color:#e7eff6;font:15px system-ui;padding:28px}h1,h2{color:#7de0ce}table{border-collapse:collapse;width:100%}th,td{padding:8px;border-bottom:1px solid #394653;text-align:left}th{color:#9eccff}p{max-width:1050px}</style><h1>INDIQUANT V9 | Execution Reality and Tail Risk</h1><p>Paper simulation only. No live orders. Initial equity $5,000. A all models; B selective Acceptance + Rotation.</p><h2>Observed quote coverage</h2><table><tr><th>Symbol</th><th>Ticks</th><th>Bars</th><th>Signals</th></tr>"+"".join(f"<tr><td>{s}</td><td>{v['ticks']:,}</td><td>{v['bars']}</td><td>{v['signals']}</td></tr>" for s,v in coverage.items())+"</table><h2>Portfolio replay</h2><table><tr><th>Portfolio</th>"+"".join(f"<th>{x}</th>" for x in columns)+"</tr>"+"".join("<tr><td>"+k+"</td>"+"".join("<td>"+fmt(v[c])+"</td>" for c in columns)+"</tr>" for k,v in summary.items())+"</table><h2>Limitations</h2>"+"".join("<p>"+html.escape(x)+"</p>" for x in result["limitations"])+"</html>"
 (D/"dashboard010.html").write_text(h,encoding="utf-8")
 print(json.dumps({"coverage":{s:{k:v for k,v in c.items() if k!="files"} for s,c in coverage.items()},"results":summary},separators=(",",":")),flush=True)


MODE="control"
TRAIN_SPREAD={}
LOCK=150.