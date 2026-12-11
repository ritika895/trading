import csv,json,hashlib,ast,math,unittest
from pathlib import Path
from collections import defaultdict
import numpy as np
import replay010 as r
D=Path(__file__).resolve().parent
class Tests(unittest.TestCase):
 def test_quote_side(self):
  self.assertAlmostEqual(r.quote(99,101,1,0,1,1,True),101)
  self.assertAlmostEqual(r.quote(99,101,1,0,-1,1,True),99)
  self.assertAlmostEqual(r.quote(99,101,2,1,1,1,False),97)
 def test_gap_loss(self):
  t=np.array([0,1000,70000]);b=np.array([100.,99.8,95.]);a=b+.1
  sp={"tick":.1,"contract":100,"profit_currency":"USD"}
  stamp,ex,why,closed,path=r.scenario_path(t,b,a,0,1,100.1,99,105,.1,sp,1,0,999999,999999,-500)
  self.assertEqual(why,"stop_gap");self.assertEqual(stamp,70000);self.assertTrue(closed);self.assertLess(path[-1],-50)
 def test_target_and_mark_path(self):
  t=np.array([0,1000,2000]);b=np.array([100.,99.5,103.]);a=b+.1
  sp={"tick":.1,"contract":100,"profit_currency":"USD"}
  _,ex,why,closed,path=r.scenario_path(t,b,a,0,1,100.1,99,102,.1,sp,1,0,999999,999999,-500)
  self.assertEqual(why,"target");self.assertEqual(ex,102);self.assertTrue(closed);self.assertLess(min(path),0);self.assertGreater(path[-1],0)
 def test_open_at_data_end(self):
  t=np.array([0,1000]);b=np.array([100.,100.2]);a=b+.1
  sp={"tick":.1,"contract":100,"profit_currency":"USD"}
  _,_,why,closed,_=r.scenario_path(t,b,a,0,1,100.1,99,103,.1,sp,1,0,999999,999999,-500)
  self.assertFalse(closed);self.assertEqual(why,"open_at_data_end")
 def test_daily_guard(self):
  t=np.array([0,1000]);b=np.array([100.,99.5]);a=b+.1
  sp={"tick":.1,"contract":100,"profit_currency":"USD"}
  _,_,why,closed,_=r.scenario_path(t,b,a,0,1,100.1,98,105,.1,sp,1,0,999999,999999,-5)
  self.assertEqual(why,"daily_loss_guard");self.assertTrue(closed)
def main():
 suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests);test=unittest.TextTestRunner(verbosity=2).run(suite);assert test.wasSuccessful()
 rep=json.loads((D/"report010.json").read_text());rows=list(csv.DictReader((D/"trade_journal.csv").open(encoding="utf-8")));g=defaultdict(list)
 for x in rows:
  k=x["portfolio"]+"/"+x["scenario"];g[k].append(x)
  assert int(x["entry_ms"])<=int(x["exit_ms"]) and 0<float(x["planned_risk"])<=25+1e-8
  assert abs(float(x["R"])-float(x["pnl"])/float(x["planned_risk"]))<1e-9
  assert float(x["MAE_R"])<=float(x["R"])+1e-8 and float(x["MFE_R"])>=float(x["R"])-1e-8
  assert x["closed"]=="True"
 for k,z in g.items():
  m=rep["results"][k];assert len(z)==m["trades"] and abs(sum(float(x["pnl"]) for x in z)-m["net_closed"])<1e-6
  assert all(int(a["exit_ms"])<int(b["entry_ms"]) for a,b in zip(z,z[1:]))
  assert m["max_marked_dd"]+1e-8>=m["max_closed_dd"]
 for c in rep["coverage"].values():
  for f in c["files"]:assert hashlib.sha256((D/"quotes"/f["file"]).read_bytes()).hexdigest()==f["sha256"]
 for f in [D/"collect010.py",D/"replay010.py"]:
  tree=ast.parse(f.read_text(encoding="utf-8-sig"))
  assert not any(isinstance(n,ast.Attribute) and n.attr in ("order_send","order_check") for n in ast.walk(tree))
 # Reconstruct prior extreme-loss record, no claim of tick-level validation for this earlier date.
 old=Path.home()/"Documents"/"INDIQUANT-Research-009"/"trades.csv"
 rr=list(csv.DictReader(old.open(encoding="utf-8")));prior=min((x for x in rr if x["variant"]=="B" and x["split"]=="holdout" and x["stress"]=="False"),key=lambda x:float(x["R"]))
 result={"tested":test.testsRun,"all_passed":True,"journal_records":len(rows),"groups":len(g),"data_hashes":True,"simulated_risk_caps":True,"non_overlapping_positions":True,"no_order_api":True,"historical_009_worst":prior}
 (D/"verification010.json").write_text(json.dumps(result,indent=2));print(json.dumps(result))
if __name__=="__main__":main()