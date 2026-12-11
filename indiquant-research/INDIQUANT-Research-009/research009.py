import csv, math, json, statistics as st, random, hashlib, html
from pathlib import Path
from datetime import datetime
from collections import defaultdict, Counter

ROOT=Path.home()/"Documents"/"Jarvis_Institutional"
OUT=Path(__file__).resolve().parent
SOURCE=ROOT/"mechanics_XAUUSD.csv"
ARCH=Path.home()/"Documents"/"INDIQUANT-Reliability-20261209"/"causal_spread_trades.csv"
START=5000.; DAILY=45.; CAP=25.; TICK=.01
MODELS=("accept","failed","rotation")
CONFIG={"A":{"models":MODELS,"filter":False,"adaptive":False},"B":{"models":("accept","rotation"),"filter":False,"adaptive":False},"C":{"models":("accept","rotation"),"filter":True,"adaptive":False},"D":{"models":("accept","rotation"),"filter":True,"adaptive":True}}
RULES={"trend_efficiency":.30,"balance_efficiency":.20,"shock_ratio":1.5,"trend_lookback":32,"recent_vol_bars":16,"reference_vol_bars":96,"adaptive_drawdown_usd":20,"adaptive_multiplier":.5,"seed":9009,"bootstrap_block_days":5,"bootstrap_reps":2000}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def finite(s):
 try:return float(s)
 except (ValueError,TypeError):return math.nan
bars=list(csv.DictReader(SOURCE.open(encoding="utf-8-sig")))
for a in bars:
 a["time"]=datetime.fromisoformat(a["timestamp"])
 for k in ("open","high","low","close","spread","val","vah","poc","vwap","range_high","range_low"):a[k]=finite(a[k])
assert all(bars[i]["time"]<bars[i+1]["time"] for i in range(len(bars)-1))
cut=int(len(bars)*.7)
splits={"development":(113,cut),"holdout":(cut,len(bars))}
tr=[max(a["high"]-a["low"],abs(a["high"]-bars[i-1]["close"]),abs(a["low"]-bars[i-1]["close"])) if i and (a["time"]-bars[i-1]["time"]).total_seconds()==900 else a["high"]-a["low"] for i,a in enumerate(bars)]
def classify(i):
 if i<112:return ("warmup",0,0,0)
 c=[z["close"] for z in bars[i-32:i+1]]
 diff=c[-1]-c[0];path=sum(abs(y-x) for x,y in zip(c,c[1:]));er=abs(diff)/path if path else 0
 ref=st.median(tr[i-111:i-15]);rr=st.mean(tr[i-15:i+1])/ref if ref>0 else math.inf
 direction=1 if diff>0 else -1 if diff<0 else 0
 regime="shock" if rr>1.5 else "trend" if er>=.30 else "balance" if er<=.20 else "transition"
 return regime,direction,er,rr
regimes=[classify(i) for i in range(len(bars))]
def eligible(model,sign,i):
 r,d,_,_=regimes[i]
 return (model=="accept" and r=="trend" and sign==d) or (model=="rotation" and r=="balance")
def replay(variant,split,stress=False):
 cfg=CONFIG[variant];start,end=splits[split];i=start;cash=peak=START;day=None;daily=0.;n=0;out=[];skip=Counter()
 while i<end-1:
  a,b=bars[i:i+2];t=b["time"];dt=t.date()
  if dt!=day:day=dt;daily=0.;n=0
  if (t-a["time"]).total_seconds()!=900:i+=1;skip["gap_entry"]+=1;continue
  if n>=5 or daily-CAP < -DAILY:i+=1;skip["daily_limit"]+=1;continue
  placed=False
  for m in cfg["models"]:
   sign=1 if a[m+"_long"]=="True" else -1 if a[m+"_short"]=="True" else 0
   if not sign:continue
   if cfg["filter"] and not eligible(m,sign,i):skip["regime"]+=1;continue
   spread=max(TICK,a["spread"]*TICK)*(2 if stress else 1)
   entry=b["open"]+(spread if sign>0 else 0)
   low,high=(a["vah"],a["val"]) if m=="accept" else (a["val"],a["vah"])
   if not all(math.isfinite(x) for x in [spread,low,high,entry]):continue
   stop=math.floor((min(a["low"],low)-TICK)/TICK)*TICK if sign>0 else math.ceil((max(a["high"],high)+TICK)/TICK)*TICK
   if sign*(entry-stop)<=0 or stop<=0 or spread>abs(entry-stop)*.15:skip["spread_stop"]+=1;continue
   fee_per_lot=14 if stress else 11
   unit=abs(entry-stop)*100+fee_per_lot
   budget=min(CAP,DAILY+daily,.005*cash)
   if cfg["adaptive"] and peak-cash>=20:budget*=.5
   q=math.floor(budget/unit*100+1e-9)/100
   risk=q*unit
   if q<.01:skip["minimum_lot"]+=1;continue
   fee=q*fee_per_lot
   target=a["range_high" if sign>0 else "range_low"] if m=="accept" else a["poc" if m=="rotation" else "vah" if sign>0 else "val"]
   if not math.isfinite(target):continue
   target=round(target/TICK)*TICK
   if sign*(target-entry)*q*100-fee<2*risk or q*100*entry/10>cash:skip["reward_margin"]+=1;continue
   adj=spread if sign<0 else 0.;j=i+1;ex=entry;reason="timeout"
   for k in range(i+1,min(i+13,end)):
    z=bars[k];j=k
    if k>i+1 and (z["time"]-bars[k-1]["time"]).total_seconds()!=900:ex=z["open"]+adj;reason="gap_exit";break
    if z["time"].date()!=day:j=k-1;ex=bars[j]["close"]+adj;reason="day_boundary";break
    lo=z["low"]+adj;hi=z["high"]+adj;op=z["open"]+adj
    if (lo<=stop if sign>0 else hi>=stop):ex=min(stop,op) if sign>0 else max(stop,op);reason="stop";break
    if (hi>=target if sign>0 else lo<=target):ex=target;reason="target";break
    ex=z["close"]+adj
   pnl=sign*(ex-entry)*q*100-fee
   cash+=pnl;peak=max(peak,cash);daily+=pnl;n+=1
   r,d,er,rr=regimes[i]
   out.append(dict(variant=variant,split=split,stress=stress,model=m,entry_time=str(t),exit_time=str(bars[j]["time"]),signal_time=str(a["time"]),regime=r,direction=sign,efficiency=er,vol_ratio=rr,entry=entry,stop=stop,target=target,exit=ex,lots=q,pnl=pnl,planned_risk=risk,R=pnl/risk,equity=cash,drawdown=peak-cash,reason=reason))
   i=j+1;placed=True;break
  if not placed:i+=1
 return out,dict(skip)
def ci_block(rows,start,end,field="R",seed=9009):
 days=sorted({b["time"].date().isoformat() for b in bars[start:end]})
 by=defaultdict(list)
 for r in rows:by[r["entry_time"][:10]].append(r[field])
 if not rows or len(days)<5:return None
 vals=[(sum(by[d]),len(by[d])) for d in days];n=len(vals);rng=random.Random(seed);samples=[]
 for _ in range(2000):
  s=count=0
  for _ in range(math.ceil(n/5)):
   j=rng.randrange(n)
   for k in range(5):
    x,c=vals[(j+k)%n];s+=x;count+=c
  if count:samples.append(s/count)
 samples.sort()
 return [samples[int(.025*(len(samples)-1))],samples[int(.975*(len(samples)-1))]] if samples else None
def metrics(rows,split):
 a=[r["R"] for r in rows];p=[r["pnl"] for r in rows];n=len(a)
 gain=sum(x for x in p if x>0);loss=-sum(x for x in p if x<0)
 rg=sum(x for x in a if x>0);rl=-sum(x for x in a if x<0)
 return {"trades":n,"days":len(set(r["entry_time"][:10] for r in rows)),"net":round(sum(p),3),"pf":round(gain/loss,4) if loss else None,"pf_R":round(rg/rl,4) if rl else None,"expectancy_R":round(st.mean(a),5) if a else None,"win_rate":round(100*sum(x>0 for x in p)/n,2) if n else None,"max_closed_trade_dd":round(max((r["drawdown"] for r in rows),default=0),3),"without_best_R":round(sum(a)-max(a),5) if a else None,"worst_R":round(min(a),5) if a else None,"es_5pct_R":round(st.mean(sorted(a)[:max(1,math.ceil(n*.05))]),5) if a else None,"ci95_R":ci_block(rows,*splits[split]),"model_counts":dict(Counter(r["model"] for r in rows))}
def attribution():
 stamp={str(b["time"]):i for i,b in enumerate(bars)};g=defaultdict(list);missing=0
 for x in csv.DictReader(ARCH.open(encoding="utf-8-sig")):
  j=stamp.get(str(datetime.fromisoformat(x["entry_time"])))
  if j is None or j<1:missing+=1;continue
  i=j-1;r,d,e,v=regimes[i];sign=1 if x["direction"]=="LONG" else -1
  y=float(x["pnl"])/float(x["planned_risk"])
  g[(x["split"],x["model"],r)].append(y)
  g[(x["split"],x["model"],"eligible" if eligible(x["model"],sign,i) else "not_eligible")].append(y)
 return {"unmatched":missing,"groups":[{"split":s,"model":m,"regime":r,"n":len(a),"mean_R":round(st.mean(a),4),"sum_R":round(sum(a),4)} for (s,m,r),a in sorted(g.items())]}
def paired_difference(a,b,split):
 start,end=splits[split];days=sorted({z["time"].date().isoformat() for z in bars[start:end]});d=defaultdict(float)
 for x in a:d[x["entry_time"][:10]]+=x["pnl"]
 for x in b:d[x["entry_time"][:10]]-=x["pnl"]
 v=[d[x] for x in days];n=len(v);rng=random.Random(9009);samples=[]
 for _ in range(2000):
  s=0
  for _ in range(math.ceil(n/5)):
   j=rng.randrange(n)
   s+=sum(v[(j+k)%n] for k in range(5))
  samples.append(s/(math.ceil(n/5)*5))
 samples.sort()
 return {"net_delta":round(sum(v),3),"mean_daily_delta":round(st.mean(v),4),"ci95_mean_daily_delta":[round(samples[49],5),round(samples[1949],5)]}
allrows=[];summ={};data={};skips={}
for stress in (False,True):
 for variant in CONFIG:
  for split in splits:
   key=f"{variant}/{split}/{'stress' if stress else 'base'}"
   rows,sk=replay(variant,split,stress);allrows.extend(rows);data[key]=rows;summ[key]=metrics(rows,split);skips[key]=sk
comparisons={f"{x}-{y}/{s}":paired_difference(data[f"{x}/{s}/base"],data[f"{y}/{s}/base"],s) for x,y in [("B","A"),("C","B"),("D","C")] for s in splits}
gates={}
for v in CONFIG:
 m=summ[f"{v}/holdout/base"];stress=summ[f"{v}/holdout/stress"];ci=m["ci95_R"]
 gates[v]={"sample":m["trades"]>=30 and m["days"]>=20,"positive":m["expectancy_R"] is not None and m["expectancy_R"]>0 and m["pf"] is not None and m["pf"]>1,"ci_positive":ci is not None and ci[0]>0,"best_trade_survival":m["without_best_R"] is not None and m["without_best_R"]>0,"stress_positive":stress["expectancy_R"] is not None and stress["expectancy_R"]>0}
 gates[v]["historical_screen_pass"]=all(gates[v].values())
report={"study":"009","mode":"historical research only","source":str(SOURCE),"source_sha256":sha(SOURCE),"archive_source":str(ARCH),"archive_sha256":sha(ARCH),"bars":len(bars),"split_index":cut,"date_ranges":{s:[str(bars[a]["time"]),str(bars[b-1]["time"])] for s,(a,b) in splits.items()},"rules":RULES,"variants":CONFIG,"assumptions":{"start_equity":START,"risk_cap":CAP,"daily_limit":DAILY,"max_daily_entries":5,"base_commission_slippage_per_lot":11,"stress_fee_per_lot":14,"stress_spread_multiplier":2,"execution":"prior signal bar spread; next open; stop first if ambiguous; fixed spread proxy; gap exit next open; one portfolio position at a time","limitations":"bar based proxy not quote replay; closed trade drawdown only; no live approval; repeated exposure to existing holdout means exploratory not untouched; thresholds fixed before run but hypotheses motivated by prior findings; bootstrap approximate and not multiplicity-adjusted"},"metrics":summ,"paired":comparisons,"gates":gates,"skips":skips,"attribution":attribution()}
with (OUT/"trades.csv").open("w",newline="",encoding="utf-8") as f:
 w=csv.DictWriter(f,fieldnames=list(allrows[0]));w.writeheader();w.writerows(allrows)
(OUT/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
def fmt(v):return "N/A" if v is None else f"{v:.3f}" if isinstance(v,float) else str(v)
def table(headers,rows):
 return "<table><thead><tr>"+"".join(f"<th>{html.escape(str(x))}</th>" for x in headers)+"</tr></thead><tbody>"+"".join("<tr>"+"".join(f"<td>{html.escape(fmt(x))}</td>" for x in r)+"</tr>" for r in rows)+"</tbody></table>"
headers=["Variant","Split","Costs","Trades","Days","Net $","PF","Mean R","95% CI R","Max closed DD $","Without best R"]
rows=[]
for k,m in summ.items():
 v,s,c=k.split("/");rows.append([v,s,c,m["trades"],m["days"],m["net"],m["pf"],m["expectancy_R"],str([round(z,3) for z in m["ci95_R"]]) if m["ci95_R"] else None,m["max_closed_trade_dd"],m["without_best_R"]])
h="<html lang='en'><meta charset='utf-8'><title>INDIQUANT | Research 009</title><style>body{background:#101722;color:#e6edf5;font:15px system-ui;margin:36px}h1,h2{color:#76dfcf}table{width:100%;border-collapse:collapse;margin:16px 0 28px}td,th{padding:8px;text-align:left;border-bottom:1px solid #314050}th{color:#9eccff}p{max-width:1000px;line-height:1.6}code{color:#f0bd70}</style><h1>INDIQUANT V9 | Research 009</h1><p>Exploratory historical comparison. NOT validated for live trading. A=all models, B=Acceptance+Rotation, C=B+regime, D=C+adaptive sizing. Fixed rules and one position at a time. Stress doubles spread and increases fee proxy. Neither live trades nor V8 modifications.</p><h2>Portfolio comparison</h2>"+table(headers,rows)+"<h2>Historical screening gates</h2>"+table(["Variant","Sample","Positive","CI positive","Best trade","Stress positive","Pass"],[[v,*g.values()] for v,g in gates.items()])+"<h2>Paired daily net P&L differences</h2>"+table(["Comparison","Net delta","Mean daily delta","95% CI"],[[k,v["net_delta"],v["mean_daily_delta"],v["ci95_mean_daily_delta"]] for k,v in comparisons.items()])+"<h2>Archived trade regime attribution</h2>"+table(["Split","Model","Regime","N","Mean R","Sum R"],[list(x.values()) for x in report["attribution"]["groups"]])+"<p>Source: "+html.escape(str(SOURCE))+"<br>SHA-256: "+report["source_sha256"]+"</p><p>"+html.escape(report["assumptions"]["limitations"])+"</p></html>"
(OUT/"dashboard.html").write_text(h,encoding="utf-8")
print(json.dumps({"bars":len(bars),"dates":report["date_ranges"],"metrics":summ,"paired":comparisons,"gates":gates,"attribution":report["attribution"],"output":str(OUT)},separators=(",",":")),flush=True)