from pathlib import Path
import unittest, json, copy
from production_gate import preliminary_belt_torque,evaluate
SRC=Path(__file__).parent/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class PhysicalLockoutTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.gate=evaluate(SRC)
 def test_no_power(self):self.assertFalse(self.gate['power_up_permission'])
 def test_no_motion_command(self):self.assertFalse(self.gate['firmware_motion_command_permission'])
 def test_no_manufacturing(self):self.assertFalse(self.gate['manufacturing_ready'])
 def test_no_go(self):self.assertEqual(self.gate['physical_release'],'NO_GO')
 def test_no_automatic_physical_markers(self):self.assertFalse(any(self.gate['real_hardware_evidence'].values()))
 def test_multiturn_latch_required(self):self.assertTrue(any('homing' in s for s in self.gate['required_firmware_interlocks']))
 def test_belt_delta_force_reference(self):self.assertAlmostEqual(preliminary_belt_torque(0.1)['ideal_belt_tension_difference_N'],5.235987756,places=7)
 def test_motor_torque_reference(self):self.assertAlmostEqual(preliminary_belt_torque(0.1,0.85)['motor_torque_reference_nm'],0.03921568627)
 def test_invalid_load_rejected(self):
  for x in [-1,float('nan'),float('inf'),True]:
   with self.assertRaises(ValueError):preliminary_belt_torque(x)
 def test_invalid_efficiency_rejected(self):
  for x in [0,1.1,-0.1,float('nan')]:
   with self.assertRaises(ValueError):preliminary_belt_torque(0.1,x)
if __name__=='__main__':unittest.main()