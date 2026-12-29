from __future__ import annotations
import hashlib, json, math, unittest
from pathlib import Path
import cadquery as cq
import trimesh
import revU_pulley_audit as u

class RevUReferenceAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report,cls.shapes=u.audit()
    def test_correct_original_sha(self):
        self.assertEqual(hashlib.sha256(u.SRC.read_bytes()).hexdigest(),u.SOURCE_SHA)
    def test_old_big_collision_is_real(self):
        self.assertGreater(self.report['original_belt_yaw_intersection_mm3'],600)
    def test_old_small_collision_is_real(self):
        self.assertGreater(self.report['original_belt_motor_intersection_mm3'],200)
    def test_original_pulleys_not_intersecting(self):
        self.assertLess(self.report['original_pulley_pulley_intersection_mm3'],1e-6)
    def test_nominal_gt2_tip_diameter_under_pitch_diameter(self):
        n=u.nominal_dimensions()
        self.assertAlmostEqual(2*n['pitch_radius_yaw_mm']-n['yaw_tip_diameter_mm'],.508,places=10)
        self.assertAlmostEqual(2*n['pitch_radius_motor_mm']-n['motor_tip_diameter_mm'],.508,places=10)
    def test_nominal_pulley_radius_smaller_than_original(self):
        n=u.nominal_dimensions();self.assertLess(n['yaw_tip_diameter_mm'],40.8);self.assertLess(n['motor_tip_diameter_mm'],15.2)
    def test_closed_belt_pitch_length(self):
        self.assertAlmostEqual(u.nominal_dimensions()['belt_pitch_length_mm'],208)
    def test_nominal_center_distance_unchanged(self):
        self.assertAlmostEqual(u.nominal_dimensions()['center_distance_mm'],62.70278527202826,places=6)
    def test_pulley_tip_bore_positive_wall(self):
        self.assertGreater(u.nominal_dimensions()['reference_tip_radius_yaw_mm'],u.RING_BORE)
    def test_guide_no_yaw_overlap(self):
        self.assertLess(self.report['corrected_yaw_pulley_guide_intersection_mm3'],1e-4)
    def test_guide_no_motor_overlap(self):
        self.assertLess(self.report['corrected_motor_pulley_guide_intersection_mm3'],1e-4)
    def test_corrected_pulleys_no_overlap(self):
        self.assertLess(self.report['corrected_pulley_pulley_intersection_mm3'],1e-4)
    def test_guide_not_belt(self):
        self.assertFalse(self.report['reference_guide_is_real_belt'])
        self.assertFalse(self.report['GT2_teeth_and_belt_engagement_defined'])
    def test_fails_closed_for_hardware(self):
        self.assertEqual(self.report['physical_release'],'NO_GO')
        self.assertFalse(self.report['power_up_permission'])
    def test_gt2_assembly_still_unknown(self):
        self.assertFalse(self.report['belt_sweep_vs_robot_whole_angle_certified'])
        self.assertFalse(self.report['OEM_motor_shaft_adapter_and_output_coupling_defined'])
    def test_3d_reference_shapes_are_single_solids(self):
        for p in self.shapes.values():
            self.assertEqual(len(p.solids().vals()),1)
            self.assertGreater(p.val().Volume(),0)
    def test_output_scene_retains_all_original_meshes(self):
        glb=u.OUTPUT/'CANO_R1_V2_REVU_48_NODE_PITCH_GUIDE_ONLY.glb'
        sc=trimesh.load(str(glb),force='scene',process=False)
        self.assertEqual(len(sc.geometry),48)
        orig=trimesh.load(str(u.SRC),force='scene',process=False)
        self.assertTrue(set(orig.geometry).issubset(set(sc.geometry)))
    def test_boolean_rejects_synthetic_overlap(self):
        b=cq.Workplane('XY').box(5,5,5)
        self.assertGreater(u.intersection_volume(b,b.translate((1,0,0))),70)
    def test_boolean_rejects_nonoverlap(self):
        a=cq.Workplane('XY').box(3,3,3)
        self.assertLess(u.intersection_volume(a,a.translate((15,0,0))),1e-6)
    def test_baseline_20t_and_60t_are_not_gt2_diameters(self):
        n=u.nominal_dimensions()
        self.assertGreater(15.2-n['motor_tip_diameter_mm'],2)
        self.assertGreater(40.8-n['yaw_tip_diameter_mm'],2)
    def test_report_preserves_unknowns(self):
        self.assertFalse(self.report['belt_sweep_vs_robot_whole_angle_certified'])
        self.assertFalse(self.report['OEM_motor_shaft_adapter_and_output_coupling_defined'])

if __name__=='__main__':unittest.main()