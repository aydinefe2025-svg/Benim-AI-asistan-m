import hashlib
import json
from pathlib import Path
import unittest
import cadquery as cq
import trimesh
from revL_4dof import SERVO_BOX_MM, EXPECTED_SHA
from cad_motor_envelopes import build

ROOT=Path(__file__).parent
SRC=ROOT/'SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
OUT=ROOT/'output/motor_envelopes'

class TestCadPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=build(SRC,OUT)
    def test_source_sha(self):self.assertEqual(hashlib.sha256(SRC.read_bytes()).hexdigest(),EXPECTED_SHA)
    def test_preview_scene_49(self):
        scene=trimesh.load(OUT/'RevL_49PART_SCENE_MOTOR_ENVELOPES_REFERENCE_ONLY.glb',force='scene')
        self.assertEqual(len(scene.graph.nodes_geometry),49)
    def test_motor_step_four(self):
        for joint in ['yaw','shoulder','elbow','wrist']:
            file=OUT/f'{joint}_MOTOR_ENVELOPE_REFERENCE_ONLY.step'
            solids=cq.importers.importStep(str(file)).solids().vals()
            self.assertEqual(len(solids),1)
            self.assertAlmostEqual(solids[0].Volume(),20*26*34,delta=.01)
    def test_motor_stl_four(self):
        for joint in ['yaw','shoulder','elbow','wrist']:
            m=trimesh.load(OUT/f'{joint}_MOTOR_ENVELOPE_REFERENCE_ONLY.stl',force='mesh')
            self.assertTrue(m.is_watertight)
            self.assertAlmostEqual(float(m.volume),20*26*34,delta=.01)
    def test_red_aabb_hypotheses_are_unresolved(self):
        self.assertEqual(len(self.r['reference_cases']),4)
        self.assertTrue(all(c['aabb_overlap_source_count']>0 for c in self.r['reference_cases']))
        self.assertTrue(all(c['clearance_result']=='UNRESOLVED_REFERENCE_PLACEMENT' for c in self.r['reference_cases']))
    def test_no_claim_mount_certified(self):
        self.assertEqual(self.r['physical_release'],'NO_GO')
        self.assertEqual(self.r['manufacturer_hole_patterns'],'NOT_APPLIED')
        self.assertEqual(self.r['full_continuous_motion_collision'],'NOT_CHECKED')

if __name__=='__main__':unittest.main()