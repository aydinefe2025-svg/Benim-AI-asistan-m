import unittest, tempfile, json, hashlib
from pathlib import Path
from revO_adjacent_gate import load_source, candidate_for_angle, broadphase, narrowphase, run, JOINT_SWEEPS
from revH_screen import EXPECTED_SHA
SOURCE=Path(__file__).parent/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class RevOTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.meshes=load_source(SOURCE)
 def test_real_source_sha(self):self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), EXPECTED_SHA)
 def test_35_parts(self):self.assertEqual(sum(map(len,self.meshes.values())),35)
 def test_exact_sweeps(self):self.assertEqual([hi-lo+1 for _,_,_,lo,hi in JOINT_SWEEPS],[241,58,146,181])
 def test_base_yaw_rest_aabb_candidate(self):self.assertEqual(candidate_for_angle(self.meshes,'base','yaw',0,0),[('base','yaw')])
 def test_shoulder_aabb_candidate(self):self.assertEqual(candidate_for_angle(self.meshes,'yaw','upper',1,0),[('pin_shoulder','upper')])
 def test_elbow_aabb_candidate(self):self.assertEqual(candidate_for_angle(self.meshes,'upper','forearm',2,0),[('pin_elbow','forearm')])
 def test_wrist_aabb_candidate_neutral(self):self.assertEqual(candidate_for_angle(self.meshes,'forearm','wrist',3,0),[('pin_wrist','wrist')])
 def test_wrist_new_candidates_at_plus_90(self):
  cand=candidate_for_angle(self.meshes,'forearm','wrist',3,90)
  self.assertIn(('forearm','wrist_top_clamp_revB'),cand)
  self.assertIn(('forearm','wrist_bottom_clamp_revB'),cand)
 def test_wrist_new_candidate_at_minus_90(self):
  self.assertIn(('forearm_bottom_clamp_revB','wrist'),candidate_for_angle(self.meshes,'forearm','wrist',3,-90))
 def test_invalid_source_sha_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'bad.glb';f.write_bytes(SOURCE.read_bytes()[:-1])
   with self.assertRaises(ValueError):load_source(f)
 def test_negative_nonfinite_joint_angle(self):
  with self.assertRaises(ValueError):candidate_for_angle(self.meshes,'base','yaw',0,float('nan'))
 def test_broadphase_counts(self):
  b=broadphase(self.meshes)
  self.assertEqual([len(v['candidate_part_pairs']) for v in b.values()],[1,1,1,5])
  self.assertEqual(sum(v['checked_1degree_positions'] for v in b.values()),626)
 def test_fail_closed_report_without_cgal(self):
  with tempfile.TemporaryDirectory() as d:
   r=run(SOURCE,Path(d)/'report.json',do_cgal=False)
   self.assertIsNone(r['narrowphase'])
   self.assertFalse(r['whole_angle_continuum_proven_free_of_collision'])
   self.assertEqual(r['physical_release'],'NO_GO')
 def test_invalid_cgal_sampling_config(self):
  for step in (0,31):
   with self.assertRaises(ValueError):narrowphase(self.meshes,step_deg=step)
 def test_positive_cgal_control_and_rest_cases(self):
  # 3D boolean of two identical meshes must be non-empty.
  from revO_adjacent_gate import _cgal_one
  with tempfile.TemporaryDirectory() as d:
   s=self.meshes['base']['base']
   h,v=_cgal_one(s,s,d,'control','openscad')
   self.assertTrue(h);self.assertAlmostEqual(v/s.volume,1.0,places=3)
   # Base and yaw intersect only in bounding-box broad phase at neutral.
   h,v=_cgal_one(s,self.meshes['yaw']['yaw'],d,'empty','openscad')
   self.assertFalse(h);self.assertEqual(v,0)
if __name__=='__main__':unittest.main()