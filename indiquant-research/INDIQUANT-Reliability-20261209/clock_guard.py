import time,unittest
from dataclasses import dataclass
@dataclass(frozen=True)
class Snapshot:
    before:int
    after:int
    tick:int
def validate(closes,snap,minimum=400):
    if snap.after<snap.before:raise ValueError('Local clock moved backwards')
    if snap.after-snap.before>30:raise ValueError('Acquisition exceeded 30 seconds')
    if snap.tick>snap.after+2:raise ValueError('Broker quote clock ahead of acquisition end')
    if len(closes)<minimum:raise ValueError(f'Insufficient closed bars: {len(closes)} < {minimum}')
    if any(a>=b for a,b in zip(closes,closes[1:])):raise ValueError('Duplicate or unsorted bars')
    if closes[-1]>snap.after:raise ValueError('Future closed bar after acquisition end')
    return snap.after
class Tests(unittest.TestCase):
    def test_boundary(self):self.assertEqual(validate([300],Snapshot(299,301,300),1),301)
    def test_future(self):
        with self.assertRaisesRegex(ValueError,'Future closed'):validate([600],Snapshot(299,301,300),1)
    def test_short(self):
        with self.assertRaisesRegex(ValueError,'Insufficient'):validate([],Snapshot(299,301,300),1)
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):validate([300,300],Snapshot(299,301,300),1)
    def test_clock(self):
        with self.assertRaisesRegex(ValueError,'quote clock'):validate([300],Snapshot(299,301,400),1)
    def test_backward(self):
        with self.assertRaisesRegex(ValueError,'backwards'):validate([300],Snapshot(301,299,300),1)
    def test_delay(self):
        with self.assertRaisesRegex(ValueError,'exceeded'):validate([300],Snapshot(299,350,300),1)
if __name__=='__main__':unittest.main(verbosity=2)
