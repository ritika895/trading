import unittest,tempfile,datetime
from pathlib import Path
from v6_controls import plan,journal,gate
class Tests(unittest.TestCase):
 def test_risk(self):
  p=plan(3500,3495,3515);self.assertTrue(p['valid']);self.assertLessEqual(p['risk'],25)
 def test_bad_geometry(self):self.assertFalse(plan(3500,3495,3490)['valid'])
 def test_bad_rr(self):self.assertFalse(plan(3500,3495,3505)['valid'])
 def test_minlot(self):self.assertFalse(plan(3500,3400,3800)['valid'])
 def test_journal(self):
  with tempfile.TemporaryDirectory() as tmp:
   e={'bar_clock':'test','observed_utc':'test'};p=Path(tmp)/'test.db';self.assertTrue(journal(e,p));self.assertFalse(journal(e,p))
 def test_fail_closed(self):
  e={'clock_offset_seconds':7200,'open_positions':0,'currency':'USD'}
  r=gate(e,{});self.assertIn('Unverified broker clock',r);self.assertIn('Verified economic calendar unavailable',r);self.assertIn('Forward validation incomplete',r)
if __name__=='__main__':unittest.main()
