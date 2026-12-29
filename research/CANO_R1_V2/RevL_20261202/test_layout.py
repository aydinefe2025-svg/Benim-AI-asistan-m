import unittest
from pathlib import Path
import cadquery as cq
import trimesh
from outboard_layout import make,SHIFT_Y_MM
from revL_4dof import build_model, joint_properties

ROOT=Path(__file__).parent
SRC=ROOT/'SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
OUT=ROOT/'output/motor_envelopes'

class TestOutboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.report=make(SRC,OUT)
    def test_three_pitch_at_rest_have_zero_aabb_overlap(self):
        for c in self.report['motor_cases'][1:]:
            self.assertEqual(c['aabb_source_overlaps_rest_pose'],[])
    def test_yaw_still_blocked_not_marked_clear(self):
        self.assertTrue(self.report['motor_cases'][0]['aabb_source_overlaps_rest_pose'])
        self.assertFalse(self.report['motor_cases'][0]['aabb_rest_nominal_clear'])
    def test_short_shaft_not_assumed(self):
        values=[c['hypothetical_face_to_joint_axis_Y_mm'] for c in self.report['motor_cases'][1:]]
        self.assertAlmostEqual(values[0],14.5,places=6)
        self.assertAlmostEqual(values[1],16.0,places=6)
        self.assertAlmostEqual(values[2],16.0,places=6)
        self.assertTrue(all(x>10 for x in values))
    def test_4_motors_unchanged_mass_after_shift(self):
        a=build_model(SRC,18)
        b=build_model(SRC,18,motor_y_offsets_mm=SHIFT_Y_MM)
        self.assertAlmostEqual(a['mass_kg_total_scenario'],b['mass_kg_total_scenario'],places=11)
    def test_shift_changed_yaw_mass_matrix(self):
        a=build_model(SRC,18)
        b=build_model(SRC,18,motor_y_offsets_mm=SHIFT_Y_MM)
        M0=joint_properties(a,[0,0,0,0])[0]
        M1=joint_properties(b,[0,0,0,0])[0]
        self.assertGreater(abs(M0[0,0]-M1[0,0]),1e-6)
    def test_preview_49_nodes(self):
        s=trimesh.load(OUT/'R1_RevL_49PART_OUTBOARD_NEUTRAL_PREVIEW.glb',force='scene')
        self.assertEqual(len(s.graph.nodes_geometry),49)
    def test_outboard_step_valid_volume(self):
        for name in ['yaw','shoulder','elbow','wrist']:
            solids=cq.importers.importStep(str(OUT/(name+'_OFFSET_MOTOR_REFERENCE_ONLY.step'))).solids().vals()
            self.assertEqual(len(solids),1)
            self.assertAlmostEqual(solids[0].Volume(),17680,delta=.01)
    def test_unmeasured_motor_offset_rejected(self):
        with self.assertRaises(ValueError):build_model(SRC,18,motor_y_offsets_mm={'shoulder':1})
    def test_no_physical_release(self):
        self.assertEqual(self.report['safety_status'],'NO_GO')

if __name__=='__main__':unittest.main()