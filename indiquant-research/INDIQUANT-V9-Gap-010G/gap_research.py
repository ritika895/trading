import json,sys,csv,math,hashlib,html
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
import numpy as np
D=Path(__file__).resolve().parent
R=D.parent/"INDIQUANT-V9-Research-010"
sys.path.insert(0,str(R))
import replay010 as base
src=(R/"replay010.py").read_text(encoding="utf-8-sig")
# Derived copy; original engine and prospective worker are untouched.
original='s=c["symbol"];t,b,a=quotes[s];i=c["idx"];sp=spec[s];tick=sp["tick"];side=c["side"];m=c["model"]'
insert=original+'''
  if GUARD_MODE!="control" and entry_blackout(s,ms):skip["session_blackout"]+=1;continue
  if GUARD_MODE=="session_spread" and (a[i]-b[i])*mult>SPREAD_LIMIT[s]:skip["reopen_spread_guard"]+=1;continue'''
assert src.count(original)==1
src=src.replace(original,insert)
original='et,ex,reason,closed,path=scenario_path(t,b,a,i,side,entry,stop,target,q,sp,mult,slip,(day+1)*86400000,ms+3*3600000,-DAILY-daily)'
insert='''cutoff=next_cutoff(s,ms) if GUARD_MODE!="control" else ms+3*3600000
  deadline=min(ms+3*3600000,cutoff)
  et,ex,reason,closed,path=scenario_path(t,b,a,i,side,entry,stop,target,q,sp,mult,slip,(day+1)*86400000,deadline,-DAILY-daily)
  if GUARD_MODE!="control" and reason=="timeout" and deadline==cutoff:reason="scheduled_preclose_exit"'''
assert src.count(original)==1
src=src.replace(original,insert)
# Keep standalone provenance copy with original functions; use module namespace below.
src=src.replace('if __name__=="__main__":main()','')
extra='''
GUARD_MODE="control"
SPREAD_LIMIT={}
SESSION={"XAUUSD":(21*60,23*60),"EURUSD":(22*60,22*60+1),"GBPUSD":(22*60,22*60+1),"USDJPY":(22*60,22*60+1)}
def entry_blackout(s,ms):
 minute=(ms%86400000)/60000
 close,reopen=SESSION[s]
 return close-30<=minute<reopen+15
def next_cutoff(s,ms):
 day=ms//86400000;cut=day*86400000+(SESSION[s][0]-5)*60000
 if cut<=ms:cut+=86400000
 return cut
'''
generated=D/"guard_engine.py";generated.write_text(src+extra,encoding="utf-8")
import importlib.util
spec=importlib.util.spec_from_file_location("guard_engine",generated);g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
def main():
 plan=json.loads((R/"acquisition.json").read_text());cut=int(datetime(2026,12,5,tzinfo=timezone.utc).timestamp()*1000);end=plan["end"]*1000
 q={};candidates=[];training={}
 for s in base.SYMS:
  t,b,a,info=base.load(s,plan)
  q[s]=(t,b,a);candidates.extend(base.signals(s,base.bars_from(t,b,a),t))
  tr=t<cut;training[s]=float(np.median((a-b)[tr]));g.SPREAD_LIMIT[s]=3*training[s]
 candidates.sort(key=lambda x:(x["entry_ms"],base.SYMS.index(x["symbol"]),base.MODELS.index(x["model"])))
 # Boundary handling: truncate quotes before split end, reuse only earlier feature context.
 splits={"development":(plan["start"]*1000,cut),"evaluation":(cut,end)}
 report={};allrows=[]
 for mode in ("control","session","session_spread"):
  g.GUARD_MODE=mode
  for label,(a,z) in splits.items():
   qs={s:tuple(arr[:int(np.searchsorted(q[s][0],z,side="left"))] for arr in q[s]) for s in q}
   cs=[x for x in candidates if a<=x["entry_ms"]<z]
   for p in base.PORTS:
    for sc in ("base","stress_2x","stress_5x"):
     tr,m=g.replay(cs,qs,plan["specs"],p,sc,a,z)
     m["scheduled_exits"]=sum(x["reason"]=="scheduled_preclose_exit" for x in tr)
     m["session_rejections"]=m["skipped"].get("session_blackout",0)
     m["spread_guard_rejections"]=m["skipped"].get("reopen_spread_guard",0)
     key=f"{mode}/{label}/{p}/{sc}";report[key]=m
     for x in tr:allrows.append(dict(guard=mode,split=label,**x))
     print(key,m["trades"],round(m["net_closed"],2),round(m["max_marked_dd"],2),m["gap_exits"],flush=True)
 # Verify structural rules on actual journal; no hard-coded performance outcome.
 for row in allrows:
  assert row["exit_ms"]>=row["entry_ms"] and 0<row["planned_risk"]<=25+1e-7
  if row["guard"]!="control":assert not g.entry_blackout(row["symbol"],row["entry_ms"])
 for mode in ("session","session_spread"):
  assert g.entry_blackout("XAUUSD",int(datetime(2026,11,18,20,30,tzinfo=timezone.utc).timestamp()*1000))
 assert g.next_cutoff("XAUUSD",int(datetime(2026,11,18,20,0,tzinfo=timezone.utc).timestamp()*1000))==int(datetime(2026,11,18,20,55,tzinfo=timezone.utc).timestamp()*1000)
 out={"study":"010G","mode":"exploratory historical gap guard research","source_sha":hashlib.sha256((R/"replay010.py").read_bytes()).hexdigest(),"splits":{"development":"December 1-4","evaluation":"December 5-10 (already observed in 010; not untouched)"},"session_utc":{"XAUUSD":"21:00-23:00","FX":"22:00-22:01"},"rules":{"entry_blackout_minutes_before":30,"early_exit_minutes_before":5,"reopen_cooldown_minutes":15,"spread_limit_multiple":3,"training_median_spread":training},"results":report,"journal_records":len(allrows),"verified":True,"limitations":["Observed Dec 1-4 data support broker-specific winter schedule; no future schedule guarantee, DST/holidays unknown.","Fixed guards evaluated on previously viewed, small dataset; no evidence of statistical significance.","Exit at first executable quote at/after cutoff, not guaranteed beforehand; unplanned gaps remain possible.","No changes to frozen 010F or live order API."]}
 (D/"report_gap.json").write_text(json.dumps(out,indent=2,allow_nan=False))
 with (D/"gap_trades.csv").open("w",newline="",encoding="utf-8") as f:
  w=csv.DictWriter(f,fieldnames=list(allrows[0]));w.writeheader();w.writerows(allrows)
 h="<html><meta charset=utf-8><title>INDIQUANT V9 Gap Risk Research 010G</title><style>body{background:#111923;color:#e7eff6;font:15px system-ui;padding:28px}h1,h2{color:#7de0ce}table{border-collapse:collapse;width:100%}td,th{padding:8px;border-bottom:1px solid #394653;text-align:left}th{color:#9eccff}</style><h1>INDIQUANT V9 | Gap Risk Laboratory</h1><p>Exploratory paper-only study. No live orders. Control vs session protection vs session + spread cap. Development Dec 1-4; evaluation Dec 5-10 previously observed.</p><table><tr><th>Variant / split / portfolio / scenario</th><th>Trades</th><th>Net $</th><th>Marked DD $</th><th>Worst R</th><th>Gap exits</th><th>Scheduled exits</th><th>Blocked entries</th></tr>"
 for k,m in report.items():
  h+="<tr><td>"+k+"</td>"+"".join("<td>"+(f"{m[x]:.2f}" if isinstance(m[x],float) else str(m[x]))+"</td>" for x in ("trades","net_closed","max_marked_dd","worst_R","gap_exits","scheduled_exits","session_rejections"))+"</tr>"
 h+="</table><p>Historical simulation only, no guaranteed gap protection.</p></html>";(D/"dashboard_gap.html").write_text(h,encoding="utf-8")
 print(json.dumps({"results":{k:{x:m[x] for x in ("trades","net_closed","max_marked_dd","worst_R","gap_exits","loss_beyond_1R","scheduled_exits","session_rejections","spread_guard_rejections")} for k,m in report.items()},"records":len(allrows),"verified":True,"training_spread":training},separators=(",",":")),flush=True)
if __name__=="__main__":main()