import copy, hashlib, json, math, tempfile, unittest
from pathlib import Path
import cadquery as cq
import numpy as np
import trimesh
from yaw_belt_reference import (
  SOURCE_SHA256, authenticate_source, pitch_radii, open_belt_length,
  solve_center_distance, belt_centerline, reference_clearance, model,
  export_model, BELT_PITCH_MM, BELT_TEETH, DRIVER_TEETH, DRIVEN_TEETH)

SOURCE=Path(__file__).parent/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'

class YawDriveReferenceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.report=model(SOURCE)
 def test_real_sha(self):self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),SOURCE_SHA256)
 def test_source_scene(self):self.assertEqual(len(authenticate_source(SOURCE).geometry),45)
 def test_source_tampering_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'bad.glb';p.write_bytes(SOURCE.read_bytes()[:-6]+b'BADBAD')
   with self.assertRaises(ValueError):authenticate_source(p)
 def test_source_missing_rejected(self):
  with self.assertRaises(ValueError):model('/not-a-real-file.glb')
 def test_default_ratio(self):self.assertEqual(DRIVEN_TEETH/DRIVER_TEETH,3)
 def test_belt_exact_tooth_length(self):self.assertAlmostEqual(self.report['belt_analytic_pitch_length_mm'],BELT_TEETH*BELT_PITCH_MM,places=7)
 def test_correct_center_distance(self):self.assertAlmostEqual(self.report['center_distance_mm'],62.70278527202826,places=8)
 def test_repeatable_solver(self):self.assertEqual(solve_center_distance(),solve_center_distance())
 def test_center_distance_sensitive_to_belt_length(self):self.assertGreater(solve_center_distance(belt_teeth=106),solve_center_distance())
 def test_radius_ratio(self):
  r,R=pitch_radii();self.assertAlmostEqual(R/r,3)
 def test_no_external_tangent(self):
  with self.assertRaises(ValueError):open_belt_length(1,6,20)
 def test_nan_rejected(self):
  with self.assertRaises(ValueError):open_belt_length(float('nan'),6,20)
 def test_invalid_pitch_rejected(self):
  with self.assertRaises(ValueError):pitch_radii(pitch=0)
 def test_invalid_teeth_rejected(self):
  with self.assertRaises(ValueError):solve_center_distance(belt_teeth=-4)
 def test_belt_closes(self):
  x=np.asarray(self.report['belt_centerline_pitch']);self.assertLess(np.linalg.norm(x[0]-x[-1]),1e-12)
 def test_geometric_chord_matches(self):self.assertLess(abs(self.report['belt_polygonal_length_mm']-208),.05)
 def test_motor_range_one_turn_each_side(self):self.assertEqual(self.report['assumed_motor_revolutions_at_yaw_plusminus_120'],[-1,1])
 def test_motor_multiturn_homing_required(self):self.assertTrue(self.report['motor_extended_position_and_absolute_output_homing_required'])
 def test_yaw_source_sample(self):self.assertGreater(self.report['sampled_yaw_section']['nominal_bore_to_yaw_sample_gap_mm'],1.0)
 def test_belt_above_base(self):self.assertAlmostEqual(self.report['static_z_gap_belt_base_mm'],12.)
 def test_motor_stub_not_verified(self):self.assertGreater(self.report['unverified_motor_shaft_adaptor_bridge_gap_mm'],0)
 def test_output_approval_never_implied(self):self.assertEqual(self.report['physical_release'],'NO_GO')
 def test_motor_power_never_approved(self):self.assertFalse(self.report['motor_power_permission'])
 def test_belt_tooth_form_not_modeled(self):self.assertFalse(self.report['belt_tooth_profile_defined'])
 def test_output_shaft_coupling_not_modeled(self):self.assertFalse(self.report['pulley_to_yaw_torque_coupling_defined'])
 def test_motor_oem_unknown(self):self.assertTrue(self.report['motor_actual_shaft_axis_and_OEM_STEP_not_verified'])
 def test_not_fabrication_ready(self):self.assertFalse(self.report['manufacturing_ready'])
 def test_cad_shapes_importable(self):
  out=Path(__file__).parent/'output'
  for f in sorted(out.glob('*.step')):
   shape=cq.importers.importStep(str(f));self.assertGreater(shape.val().Volume(),10)
  self.assertEqual(len(list(out.glob('*.step'))),3)
 def test_glb_48_geometry_nodes(self):
  s=trimesh.load(Path(__file__).parent/'output'/'CANO_YAW_GT2_REFERENCE_48_NODE_ASSEMBLY.glb',force='scene',process=False)
  self.assertEqual(len(s.geometry),48)
 def test_belt_and_rings_not_boolean_proof(self):self.assertFalse(self.report['drivetrain_flex_and_swept_collision_clearance_proved'])
 def test_physical_torque_remains_unknown(self):self.assertFalse(self.report['real_servo_thermal_torque_test_proved'])

if __name__=='__main__':unittest.main()