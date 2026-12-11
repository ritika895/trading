import csv,json,math,hashlib
from pathlib import Path
from collections import defaultdict
from datetime import datetime
p=Path.home()/"Documents"/"INDIQUANT-Research-009"
r=json.loads((p/"report.json").read_text(encoding="utf-8"))
rows=list(csv.DictReader((p/"trades.csv").open(encoding="utf-8")))
assert hashlib.sha256(Path(r["source"]).read_bytes()).hexdigest()==r["source_sha256"]
assert hashlib.sha256(Path(r["archive_source"]).read_bytes()).hexdigest()==r["archive_sha256"]
g=defaultdict(list)
for x in rows:
 assert (datetime.fromisoformat(x["entry_time"])-datetime.fromisoformat(x["signal_time"])).total_seconds()==900
 assert datetime.fromisoformat(x["exit_time"])>=datetime.fromisoformat(x["entry_time"])
 assert abs(float(x["pnl"])/float(x["planned_risk"])-float(x["R"]))<1e-9
 if x["variant"] in ("B","C","D"):assert x["model"]!="failed"
 if x["variant"] in ("C","D"):assert (x["model"]=="accept" and x["regime"]=="trend") or (x["model"]=="rotation" and x["regime"]=="balance")
 g[f'{x["variant"]}/{x["split"]}/{"stress" if x["stress"]=="True" else "base"}'].append(x)
for k,a in g.items():
 assert len(a)==r["metrics"][k]["trades"]
 assert abs(sum(float(x["pnl"]) for x in a)-r["metrics"][k]["net"])<.001
 assert all(datetime.fromisoformat(x["exit_time"])<datetime.fromisoformat(y["entry_time"]) for x,y in zip(a,a[1:]))
 assert all(float(x["planned_risk"])<=25.000001 for x in a)
strict={}
for v in r["variants"]:
 base=r["metrics"][f"{v}/holdout/base"];stress=r["metrics"][f"{v}/holdout/stress"]
 strict[v]=bool(r["gates"][v]["historical_screen_pass"] and stress["net"]>0 and stress["pf"]>1 and stress["trades"]>=30 and stress["days"]>=20 and stress["without_best_R"]>0)
assert strict=={"A":False,"B":True,"C":False,"D":False}
result={"verified":True,"records":len(rows),"groups":len(g),"source_hashes_match":True,"causal_timing":True,"no_overlapping_positions":True,"risk_budget_checks":True,"strict_screen":strict,"note":"Loss can exceed planned risk due to price gaps. This is not quote-level validation."}
(p/"verification.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
readme="""# Research 009 | INDIQUANT V9 laboratory
Historical experiment only; no live orders, no existing source modifications.
A is a reimplemented all-model shared portfolio control, not exact V8 runtime parity.
B (Acceptance + Rotation) passes this exploratory historical screen; C/D fail. Keep C/D as research variants, not deployment choices.
Holdout was already examined in earlier research. No claim of independent confirmation. Paired daily differences have intervals crossing zero.
The report includes an approximate block-bootstrap CI; no multiple-testing adjustment.
Execution uses lagged spread proxies and next open, not executable quote fills. Worst B holdout trade was -4.343R: gaps invalidate any guarantee of capped realized risk.
Important: verify actual quoted spread, fill slippage, marked-equity drawdown and gap losses in a new, independently frozen paper-only comparison before further deployment.
Next experiment: A/B on fresh data after this study's freeze; leave existing Shadow Forward Study 007 intact. Use paired daily net P&L, risk-normalized expectancy, realized and marked equity drawdown, tail loss, sample size, and out-of-sample confidence bounds. Do not reuse this holdout to optimize thresholds.
Files: research009.py, report.json, trades.csv, dashboard.html, verify009.py, verification.json.
Reproduce: python research009.py ; python verify009.py
"""
(p/"README.md").write_text(readme,encoding="utf-8")
assert (p/"dashboard.html").stat().st_size>1000
print(json.dumps({"verification":result,"files":{x.name:x.stat().st_size for x in p.iterdir() if x.is_file()}}))