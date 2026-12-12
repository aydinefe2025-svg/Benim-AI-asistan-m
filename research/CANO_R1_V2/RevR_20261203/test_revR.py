import json,unittest,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
import numpy as np
import trimesh
from revR_yaw_sidecar import screen,write_artifacts,floor_gate,exact_aabb_gap,OUTER_BOX_MM
from revH_screen import EXPECTED_SHA
SOURCE=Path(__file__).resolve().parent/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class RevRTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.good=screen(SOURCE)
 def test_source_is_exact(self):self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),EXPECTED_SHA)
 def test_reference_candidate_model_passes(self):self.assertEqual(self.good['status'],'MODEL_SIDE_CAR_ENVELOPE_CLEAR')
 def test_all_moving_groups_checked(self):self.assertEqual(set(self.good['moving_links_all_angle_clearance']),{'yaw','upper','forearm','wrist'})
 def test_all_angle_model_gate(self):self.assertTrue(all(x['pass'] for x in self.good['moving_links_all_angle_clearance'].values()))
 def test_10mm_proof_threshold(self):self.assertTrue(all(x['minimum_proven_interval_axis_gap_mm']>10 for x in self.good['moving_links_all_angle_clearance'].values()))
 def test_base_gap(self):self.assertGreater(self.good['base_static_axis_gap_mm'],10)
 def test_table_gap(self):self.assertGreaterEqual(self.good['ground_gap_mm'],8)
 def test_centers_mapped(self):self.assertEqual(self.good['candidate_center_xyz_mm'],[0,-58,26])
 def test_yaw_transfer_not_invented(self):self.assertFalse(self.good['motor_drive_transfer_defined'])
 def test_physical_go_forbidden(self):self.assertEqual(self.good['physical_release'],'NO_GO');self.assertFalse(self.good['hardware_energization_authorized'])
 def test_missing_hardware_list(self):self.assertGreaterEqual(len(self.good['missing_physical_items']),8)
 def test_axis_collision_candidate_rejected(self):self.assertNotEqual(screen(SOURCE,[0,0,45])['status'],'MODEL_SIDE_CAR_ENVELOPE_CLEAR')
 def test_motor_below_floor_rejected(self):self.assertNotEqual(screen(SOURCE,[0,-58,16])['status'],'MODEL_SIDE_CAR_ENVELOPE_CLEAR')
 def test_near_base_overlap_rejected(self):self.assertNotEqual(screen(SOURCE,[0,-40,26])['status'],'MODEL_SIDE_CAR_ENVELOPE_CLEAR')
 def test_reject_bad_dims(self):
  with self.assertRaises(ValueError):screen(SOURCE,dims=[20,0,34])
 def test_reject_rotation_guess_not_cad(self):
  with self.assertRaises(ValueError):screen(SOURCE,dims=[20,34,26])
 def test_reject_nan(self):
  with self.assertRaises(ValueError):screen(SOURCE,center=[0,float('nan'),26])
 def test_reject_zero_target(self):
  with self.assertRaises(ValueError):screen(SOURCE,clearance_mm=0)
 def test_tampered_cad(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bad.glb';p.write_bytes(SOURCE.read_bytes()+b'x')
   with self.assertRaises(ValueError):screen(p)
 def test_missing_source(self):
  with self.assertRaises(ValueError):screen('/this/should/not/exist.glb')
 def test_floor_pure(self):self.assertEqual(floor_gate(np.array([0,-50,20.]),np.array([20.,26.,34.])),3.)
 def test_aabb_disjoint(self):
  x=exact_aabb_gap((np.array([0,0,0]),np.array([1,1,1])),(np.array([0,3,0]),np.array([1,4,1])))
  self.assertEqual(float(max(x)),2.)
 def test_artifacts_shapes(self):
  with tempfile.TemporaryDirectory() as td:
   r=write_artifacts(SOURCE,td)
   self.assertEqual(r['physical_release'],'NO_GO')
   self.assertTrue((Path(td)/'YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.step').is_file())
   mesh=trimesh.load(Path(td)/'YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.stl',force='mesh')
   self.assertTrue(mesh.is_watertight)
   self.assertTrue(np.allclose(mesh.bounds, [[-10,-71,9],[10,-45,43]],atol=.04))
   scene=trimesh.load(Path(td)/'REV_R_46_NODE_NEUTRAL_SCENE_REFERENCE_ONLY.glb',force='scene')
   self.assertEqual(len(scene.graph.nodes_geometry),46)
 def test_fabrication_flag_rejected(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaises(ValueError):write_artifacts(SOURCE,td,reference_only=False)
 def test_unknown_on_very_strict_target(self):
  self.assertNotEqual(screen(SOURCE,clearance_mm=30)['status'],'MODEL_SIDE_CAR_ENVELOPE_CLEAR')
if __name__=='__main__':unittest.main()