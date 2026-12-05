"""Independent fail-closed bench jig geometry and archive tests."""
from __future__ import annotations
import hashlib, json, math, tempfile, unittest
from pathlib import Path
import numpy as np
import cadquery as cq
import trimesh
import revV_fit_jig as v

class BeltMathTests(unittest.TestCase):
    def test_exact_length(self):
        d=v.pitch_geometry();self.assertAlmostEqual(v.belt_length(d['center_distance_exact_mm'],d['drive_pitch_radius_mm'],d['yaw_pitch_radius_mm']),208,places=9)
    def test_3_to_1(self):self.assertEqual(v.pitch_geometry()['ratio_motor_turns_per_yaw_turn'],3)
    def test_stock_teeth(self):self.assertEqual(v.pitch_geometry()['belt_teeth'],104)
    def test_exact_pitch_radius(self):self.assertAlmostEqual(v.pitch_geometry()['yaw_pitch_radius_mm'],60/math.pi,places=10)
    def test_20t_pitch_radius(self):self.assertAlmostEqual(v.pitch_geometry()['drive_pitch_radius_mm'],20/math.pi,places=10)
    def test_center_between_62_and_63(self):self.assertTrue(62<v.pitch_geometry()['center_distance_exact_mm']<63)
    def test_adjustability_is_not_zero(self):self.assertEqual(v.MOTOR_SLOT_TRAVEL_HALF,1.5)
    def test_slot_end_length_change(self):
        d=v.pitch_geometry();self.assertLess(d['approx_required_belt_length_at_endpoints_mm'][0],208);self.assertGreater(d['approx_required_belt_length_at_endpoints_mm'][1],208)
    def test_center_mismatch_rejected(self):
        d=v.pitch_geometry();self.assertGreater(abs(v.belt_length(d['center_distance_exact_mm']+1,d['drive_pitch_radius_mm'],d['yaw_pitch_radius_mm'])-208),1.8)
    def test_nonfinite_rejected(self):
        for x in (math.nan,math.inf,-math.inf):
            with self.subTest(x=x),self.assertRaises(ValueError):v.belt_length(x,2,3)
    def test_overlap_rejected(self):
        with self.assertRaises(ValueError):v.belt_length(2.0,2.0,8.0)

class CADTests(unittest.TestCase):
    def test_authenticated_source(self):self.assertEqual(len(v.source_guard().geometry),45)
    def test_modified_source_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'fake.glb';p.write_bytes(v.SRC.read_bytes()[:-1]+b'Z')
            with self.assertRaises(ValueError):v.source_guard(p)
    def test_missing_source_fails(self):
        with self.assertRaises(ValueError):v.source_guard(Path('MISSING_SOURCE_NOT_HERE.glb'))
    def test_two_main_cutouts(self):
        plate=v.plate_cad().val();c=v.pitch_geometry()['center_distance_exact_mm']
        for xy in ((0,0),(0,-c),(0,-c-1.3),(0,-c+1.3)):
            self.assertFalse(plate.isInside(cq.Vector(xy[0],xy[1],3.5)))
        for xy in ((3.1,0),(0,-c+5.0),(-3.1,-c)):
            self.assertTrue(plate.isInside(cq.Vector(xy[0],xy[1],3.5)))
    def test_slot_is_full_thickness(self):
        p=v.plate_cad().val();c=v.pitch_geometry()['center_distance_exact_mm']
        for z in (0.1,3.5,6.9):self.assertFalse(p.isInside(cq.Vector(0,-c,z)))
    def test_nominal_jig_bounds(self):
        a=v.plate_cad().val().BoundingBox();self.assertAlmostEqual(a.xlen,50);self.assertAlmostEqual(a.ylen,112);self.assertAlmostEqual(a.zlen,7)
    def test_wall_thickness_at_datum(self):
        # Outer edge (25mm) vs 17mm datum and 1.7mm radius: 6.3 mm web
        self.assertGreater(v.PLATE_W/2-(17+1.7),6)
    def test_motor_slot_end_plate_web(self):
        c=v.pitch_geometry()['center_distance_exact_mm'];low=v.PLATE_Y_CENTER-v.PLATE_LENGTH/2
        self.assertGreater(-c-(1.5+v.SHAFT_TEST_BORE_D/2)-low,5)
    def test_mount_datum_piercing(self):
        p=v.plate_cad().val()
        for x in (-17,17):
            for y in (13,-75):self.assertFalse(p.isInside(cq.Vector(x,y,3.5)))
    def test_pilot_positive_volume(self):self.assertGreater(v.yaw_pilot_insert().val().Volume(),0)
    def test_pilot_fits_ring_radially(self):self.assertGreater(v.RING_TEST_BORE_D-20.0,0.2)
    def test_pilot_bore_unblocked(self):
        p=v.yaw_pilot_insert().val()
        for z in (0.3,1.7,7.5):self.assertFalse(p.isInside(cq.Vector(0,0,z)))
    def test_pilot_wall_not_vanish(self):self.assertGreater((20.0-v.SHAFT_TEST_BORE_D)/2,7)
    def test_pulley_reference_od_values(self):
        big,small=v.nominal_wheels()
        self.assertAlmostEqual(big.val().BoundingBox().xlen,2*(60/math.pi-.254),places=4)
        self.assertAlmostEqual(small.val().BoundingBox().xlen,2*(20/math.pi-.254),places=4)
    def test_pulley_ref_not_tooth_profile(self):
        # Cross-section model is a cylinder, cannot be presented as 2GT teeth
        big,small=v.nominal_wheels();self.assertEqual(len(big.val().Faces()),4);self.assertEqual(len(small.val().Faces()),4)
    def test_pin_diameter(self):self.assertAlmostEqual(v.test_pin().val().BoundingBox().xlen,5)

class ReproTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.path=Path(cls.temp.name)
        cls.report=v.build(cls.path)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_output_count(self):self.assertEqual(len(list(self.path.iterdir())),12)
    def test_step_import(self):
        for p in self.path.glob('*.step'):
            with self.subTest(p=p.name):
                sh=cq.importers.importStep(str(p))
                self.assertEqual(len(sh.solids().vals()),1)
                self.assertGreater(sh.val().Volume(),0)
    def test_glb_six_nodes(self):self.assertEqual(len(trimesh.load(str(self.path/'BENCH_ONLY_ASSEMBLY_6_MESHES.glb'),force='scene').geometry),6)
    def test_meshes_are_closed(self):
        for p in self.path.glob('*.stl'):
            with self.subTest(p=p.name):self.assertTrue(trimesh.load_mesh(p).is_watertight)
    def test_report_no_go(self):self.assertEqual(self.report['physical_release'],'NO_GO')
    def test_report_cannot_power(self):self.assertIs(self.report['motor_power_allowed'],False)
    def test_no_gear_tooth_claim(self):self.assertIs(self.report['genuine_tooth_profile_in_CAD'],False)
    def test_no_oem_shaft(self):self.assertIs(self.report['real_motor_shaft_connection_validated'],False)
    def test_no_bearing_cert(self):self.assertIs(self.report['real_bearing_support_verified'],False)
    def test_jig_not_motor_mount(self):self.assertIs(self.report['mount_to_robot_base_validated'],False)
    def test_no_tension_cert(self):self.assertIs(self.report['real_belt_tension_verified'],False)
    def test_sha_repro(self):
        d=json.loads((self.path/'REV_V_FIT_GATE.json').read_text());self.assertEqual(d['source_sha256'],v.SOURCE_SHA)
    def test_separate_bench_scene_only(self):
        sc=trimesh.load(str(self.path/'BENCH_ONLY_ASSEMBLY_6_MESHES.glb'),force='scene')
        self.assertTrue(all('BENCH' in k or 'PIN' in k or 'OD_ONLY' in k for k in sc.geometry))

if __name__=='__main__':unittest.main()