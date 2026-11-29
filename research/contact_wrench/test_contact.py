import unittest
import numpy as np
from contact import bounds
P=[(-.045,-.02),(-.045,.02),(.045,-.02),(.045,.02)]
class TestContact(unittest.TestCase):
 def test_pure_lateral(self):
  a=bounds(P,[0,2,0],[-.02,0,0],.3)
  self.assertAlmostEqual(a['inner_N'],2/.3,places=6)
  self.assertAlmostEqual(a["outer_N"],2/.3*np.cos(np.pi/32),places=6)
 def test_pure_torsion(self):
  a=bounds(P,[0,0,0],[0,0,.03],.3)
  exact=.03/(.3*np.hypot(.045,.02))
  self.assertLessEqual(a['outer_N'],exact+1e-8)
  self.assertGreaterEqual(a['inner_N'],exact-1e-8)
 def test_combined_and_margin(self):
  a=bounds(P,[0,2,0],[-.02,0,.05],.3,min_pad=.1)
  self.assertGreater(a['outer_N'],2/.3)
  self.assertLessEqual(a['outer_N'],a['inner_N']+1e-8)
  self.assertLess(a['inner_residual'],1e-8)
  self.assertGreaterEqual(min(a['normal_reactions_N']),.1-1e-8)
 def test_bad_input(self):
  with self.assertRaises(ValueError): bounds(P,[0,2,0],[-.02,0,0],0)
 def test_degenerate_layout(self):
  with self.assertRaises(ValueError): bounds([(0,0)]*4,[0,2,0],[-.02,0,0],.3)
if __name__=='__main__': unittest.main()
