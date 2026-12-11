import unittest,tempfile,datetime as dt,sqlite3
from pathlib import Path
from unittest.mock import patch
from v6_paper import cycle
class Paper(unittest.TestCase):
 def test_lifecycle(self):
  with tempfile.TemporaryDirectory() as tmp:
   db=Path(tmp)/'paper.db'
   e=dict(observed_utc='2026-11-25T14:15:05+00:00',bar_clock='2026-11-25T16:00:00+00:00',clock_offset_seconds=7200,server='Synthetic-Demo',currency='USD',open_positions=0,bid=3500,ask=3500.15,contract_size=100,lot_step=.01,lot_min=.01,primary_long=True,primary_short=False,low=3495,high=3501,vah=3496,val=3490,range_high=3520,range_low=3480)
   cfg={'verified_clock_offset_seconds':7200,'calendar':{'verified_at':'2026-11-25T14:00:00+00:00','coverage_complete':True,'events':[]}}
   with patch('v6_controls.config',return_value=cfg):
    a=cycle(e,db);self.assertEqual(a['open'],1,a)
    b=cycle(e,db);self.assertEqual(b['open'],1,b)
    e.update(bid=3520,ask=3520.15,observed_utc='2026-11-25T14:16:00+00:00')
    c=cycle(e,db);self.assertEqual(c['completed'],1,c);self.assertGreater(c['net'],0)
 def test_blocked(self):
  with tempfile.TemporaryDirectory() as tmp:
   e=dict(observed_utc='2026-11-25T14:15:05+00:00',bid=3500,ask=3500.15,clock_offset_seconds=7200)
   with patch('v6_controls.config',return_value={}):self.assertIn('BLOCKED',cycle(e,Path(tmp)/'paper.db')['status'])
if __name__=='__main__':unittest.main()
