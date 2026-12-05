from pathlib import Path
import unittest
from orientation_crosscheck import crosscheck

SRC=Path(__file__).parent/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class OrientationRegression(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.d=crosscheck(SRC)
 def test_100_short_belt_fails_base(self):self.assertLess(self.d['cases'][0]['min_static_base_axis_gap_mm'],10)
 def test_104_better_base(self):self.assertGreater(self.d['cases'][1]['min_static_base_axis_gap_mm'],10)
 def test_104_still_unknown(self):self.assertFalse(self.d['cases'][1]['all_orientations_certified'])
 def test_104_wrist_unknown(self):self.assertEqual(self.d['cases'][1]['unresolved_link_gates_by_case']['wrist'],6)
 def test_104_not_hardware_go(self):self.assertEqual(self.d['physical_release'],'NO_GO')
 def test_104_all_angles_not_claimed(self):self.assertFalse(self.d['moving_wrist_whole_angle_clearance_certified'])
 def test_full_drivetrain_not_claimed(self):self.assertFalse(self.d['whole_drivetrain_cable_belt_swept_clearance_certified'])
if __name__=='__main__':unittest.main()