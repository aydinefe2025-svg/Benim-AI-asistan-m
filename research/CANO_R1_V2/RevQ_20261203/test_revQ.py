import json
import math
from pathlib import Path
import tempfile
import unittest
import numpy as np
import trimesh
from solid_winding import occupancy,solid_pair_midpoint_test
from revP_continuous import sweep_pair
from audit_revq import build

ROOT=Path(__file__).parent
SRC=ROOT/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
PREV=ROOT/'REV_P_REPORT.json'

class RevQVolumeLogicTests(unittest.TestCase):
    def test_inside_outside_analytic_box(self):
        b=trimesh.creation.box(extents=[10,10,10])
        self.assertEqual(occupancy(b,[0,0,0]),'INSIDE')
        self.assertEqual(occupancy(b,[9,0,0]),'OUTSIDE')
    def test_boundary_contact_unknown(self):
        b=trimesh.creation.box(extents=[10,10,10])
        self.assertEqual(occupancy(b,[5,5,5]),'UNKNOWN')
    def test_surface_only_false_positive_when_one_solid_nested(self):
        big=trimesh.creation.box(extents=[10,10,10]);small=trimesh.creation.box(extents=[1,1,1])
        # Closed surfaces never touch yet the solid volumes DO overlap.
        surface=sweep_pair(big,small,0,np.zeros(3),0,0,max_depth=2,max_boxes=40)
        self.assertTrue(surface['whole_angle_model_proven_triangle_nonintersection'])
        self.assertEqual(solid_pair_midpoint_test(big,small)['status'],'NESTED_OR_INTERSECTING')
    def test_disjoint_closed_solids(self):
        big=trimesh.creation.box(extents=[10,10,10]);small=trimesh.creation.box(extents=[1,1,1]);small.apply_translation([20,0,0])
        self.assertEqual(solid_pair_midpoint_test(big,small)['status'],'NO_NESTING_AT_REFERENCE_POSE')
    def test_reversed_input_nested_also_rejected(self):
        big=trimesh.creation.box(extents=[10,10,10]);small=trimesh.creation.box(extents=[1,1,1])
        self.assertEqual(solid_pair_midpoint_test(small,big)['status'],'NESTED_OR_INTERSECTING')
    def test_nonwatertight_unknown(self):
        bad=trimesh.creation.box(extents=[1,1,1]);bad.update_faces(np.arange(len(bad.faces)-1))
        good=trimesh.creation.box(extents=[10,10,10])
        self.assertEqual(solid_pair_midpoint_test(bad,good)['status'],'UNKNOWN')
    def test_nan_point_unknown(self):
        b=trimesh.creation.box(extents=[1,1,1])
        self.assertEqual(occupancy(b,[np.nan,0,0]),'UNKNOWN')
    def test_open_surface_false_positive_containment_blocked(self):
        good=trimesh.creation.box(extents=[10,10,10]);bad=trimesh.creation.box(extents=[1,1,1]);bad.update_faces(np.arange(len(bad.faces)-1))
        self.assertEqual(occupancy(bad,[0,0,0]),'UNKNOWN')
    def test_hemisphere_or_topology_tamper_disallowed(self):
        bad=trimesh.creation.box(extents=[1,1,1]);bad.invert()
        # Wrong normal orientation is invalid as a positive solid volume.
        self.assertEqual(occupancy(bad,[0,0,0]),'UNKNOWN')

class RevQAuthenticityTests(unittest.TestCase):
    def test_actual_rev_c_cad_all_ten_containment_checks(self):
        with tempfile.TemporaryDirectory() as d:
            out=build(SRC,PREV,Path(d)/'revq.json')
            self.assertEqual(out['model_solid_status'],'MODEL_SOLID_SEPARATION_CONDITIONALLY_SUPPORTED')
            self.assertEqual(len(out['containment_reference_checks']),10)
            self.assertTrue(all(x['result']=='NO_NESTING_AT_REFERENCE_POSE' for x in out['containment_reference_checks']))
            self.assertEqual(out['physical_release'],'NO_GO')
            self.assertFalse(out['hardware_energization_authorized'])
    def test_corrupted_source_sha_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.glb';p.write_bytes(SRC.read_bytes()[:-3])
            with self.assertRaises(ValueError):build(p,PREV,Path(d)/'result.json')
    def test_forged_rev_p_boolean_fails_sha_anchor(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'fraud.json';data=json.loads(PREV.read_text());data['all_210_adjacent_source_part_pairs_model_separated']=True;data['physical_release']='GO'
            p.write_text(json.dumps(data))
            with self.assertRaises(ValueError):build(SRC,p,Path(d)/'result.json')
    def test_missing_rev_p_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):build(SRC,Path(d)/'missing.json',Path(d)/'result.json')

if __name__=='__main__':unittest.main()