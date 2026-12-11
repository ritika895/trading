import unittest,datetime as dt
from v6_account_risk import assess,trading_day
class Risk(unittest.TestCase):
 def test_clear(self):self.assertTrue(assess(5000,5000,5000,5000,0,0,25,verified=True)['allowed'])
 def test_unverified(self):self.assertFalse(assess(5000,5000,5000,5000,0,0,25)['allowed'])
 def test_daily(self):self.assertFalse(assess(4970,4970,5000,5000,0,1,25,verified=True)['allowed'])
 def test_position(self):self.assertFalse(assess(5000,5000,5000,5000,1,0,25,verified=True)['allowed'])
 def test_count(self):self.assertFalse(assess(5000,5000,5000,5000,0,5,25,verified=True)['allowed'])
 def test_reset(self):self.assertEqual(trading_day(dt.datetime(2026,11,25,22,0,tzinfo=dt.timezone.utc)),'2026-11-26')
if __name__=='__main__':unittest.main()
