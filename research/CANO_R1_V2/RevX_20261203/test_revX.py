import math, json, csv, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import revX_power_belt_gate as x

class RevXPreflightTests(unittest.TestCase):
 def test_1_input_archive_pinned(self):self.assertEqual(x.verify_inputs()['RevW_source_sha256'],x.REVW_SHA)
 def test_2_archive_tamper_refused(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.zip';p.write_bytes(b'not a zip')
   with self.assertRaises(x.NoRelease):x.verify_inputs(p)
 def test_3_ratio_exact(self):self.assertAlmostEqual(x.pitch_radii_mm()[1]/x.pitch_radii_mm()[0],3)
 def test_4_belt_104_teeth(self):self.assertEqual(x.BELT_LENGTH_MM,208)
 def test_5_belt_center(self):self.assertAlmostEqual(x.solve_center_mm(),62.7027852720,7)
 def test_6_belt_length_reconstructed(self):self.assertAlmostEqual(x.open_belt_length_mm(x.solve_center_mm()),208,8)
 def test_7_center_reject_invalid(self):
  with self.assertRaises(x.NoRelease):x.open_belt_length_mm(1)
 def test_8_solver_short_rejected(self):
  with self.assertRaises(x.NoRelease):x.solve_center_mm(20)
 def test_9_xl_voltage(self):self.assertEqual((x.MOTOR_CATALOG['XL330-M288-T']['voltage_min_v'],x.MOTOR_CATALOG['XL330-M288-T']['voltage_max_v']),(3.7,6.0))
 def test_10_xc_voltage(self):self.assertEqual((x.MOTOR_CATALOG['XC330-T288-T']['voltage_min_v'],x.MOTOR_CATALOG['XC330-T288-T']['voltage_max_v']),(6.5,12.0))
 def test_11_shared_direct_power_rejected(self):
  r=x.voltage_window(list(x.MOTOR_CATALOG));self.assertFalse(r['shared_direct_power_rail_possible']);self.assertTrue(r['must_isolate_motor_power_rails'])
 def test_12_homogeneous_voltage_intersection(self):
  r=x.voltage_window(['XL330-M288-T']*4);self.assertTrue(r['shared_direct_power_rail_possible']);self.assertFalse(r['energization_authorized'])
 def test_13_invalid_model_rejected(self):
  with self.assertRaises(x.NoRelease):x.voltage_window(['XC330-M288-T'])
 def test_14_xc_est_tension(self):self.assertAlmostEqual(x.force_case('XC330-T288-T','estimated_disclosure',0)['force_difference_n'],28.9026524130,7)
 def test_15_xc_stall_tension(self):self.assertAlmostEqual(x.force_case('XC330-T288-T','instantaneous_stall',0)['force_difference_n'],144.5132620651,6)
 def test_16_xl_est_tension(self):self.assertAlmostEqual(x.force_case('XL330-M288-T','estimated_disclosure',0)['force_difference_n'],15.7079632679,6)
 def test_17_xl_stall_tension(self):self.assertAlmostEqual(x.force_case('XL330-M288-T','instantaneous_stall',0)['force_difference_n'],81.6814089933,6)
 def test_18_slack_zero_exact_lower_bound(self):
  r=x.force_case('XC330-T288-T','estimated_disclosure',0);self.assertAlmostEqual(r['motor_pulley_radial_n_screen'],r['force_difference_n'])
 def test_19_slack_increases_radial_load(self):
  a=x.force_case('XC330-T288-T','estimated_disclosure',0);b=x.force_case('XC330-T288-T','estimated_disclosure',10);self.assertGreater(b['motor_pulley_radial_n_screen'],a['motor_pulley_radial_n_screen'])
 def test_20_xc_est_radial_10n(self):self.assertAlmostEqual(x.force_case('XC330-T288-T','estimated_disclosure',10)['motor_pulley_radial_n_screen'],48.2421625591,6)
 def test_21_overhang_bending(self):
  a=x.force_case('XC330-T288-T','estimated_disclosure',10,overhang_mm=10);self.assertAlmostEqual(a['motor_pulley_bending_moment_nm_screen'],a['motor_pulley_radial_n_screen']*.01)
 def test_22_efficiency_is_illustrative(self):self.assertAlmostEqual(x.force_case('XC330-T288-T','estimated_disclosure',0)['output_yaw_torque_nm_ideal_efficiency_screen'],.4692)
 def test_23_invalid_slack_fail_closed(self):
  with self.assertRaises(x.NoRelease):x.force_case('XC330-T288-T','estimated_disclosure',-1)
 def test_24_invalid_eta_fail_closed(self):
  with self.assertRaises(x.NoRelease):x.force_case('XC330-T288-T','estimated_disclosure',0,efficiency=1.05)
 def test_25_nan_rejected(self):
  with self.assertRaises(x.NoRelease):x.force_case('XC330-T288-T','estimated_disclosure',float('nan'))
 def test_26_unknown_torque_label_rejected(self):
  with self.assertRaises(x.NoRelease):x.force_case('XC330-T288-T','continuous_rated',0)
 def test_27_result_has_16_cases(self):self.assertEqual(len(x.build()['force_cases']),16)
 def test_28_result_never_approves(self):
  r=x.build();self.assertEqual(r['mechanical_design_release'],'NO_GO');self.assertFalse(r['robot_energization_authorized']);self.assertFalse(r['permission_to_merge_into_live_control'])
 def test_29_all_cases_keep_unknown_load_rating(self):self.assertTrue(all(c['unknown_bearing_radial_load_capacity'] and not c['qualified_design_load'] for c in x.build()['force_cases']))
 def test_30_disclosure_different_from_stall(self):
  for m in x.MOTOR_CATALOG:
   self.assertLess(x.MOTOR_CATALOG[m]['est_torque_nm'],x.MOTOR_CATALOG[m]['instant_stall_nm'])
 def test_31_csv_schema(self):
  x.build()
  with (x.ROOT/'output/REV_X_LOAD_CASES.csv').open(newline='') as f:
   rows=list(csv.DictReader(f));self.assertEqual(len(rows),16);self.assertEqual(rows[0]['model'],'XL330-M288-T')
 def test_32_vendor_source_field_grounded(self):self.assertIn('robotis.us',x.MOTOR_CATALOG['XC330-T288-T']['source'])
 def test_33_robust_gate_self_reference(self):self.assertFalse(x.build()['input_provenance']['canonical_official_oem_step_verified'])
if __name__=='__main__':unittest.main()