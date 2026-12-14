"""Positive and negative CAD tests; never a load-bearing release test."""
import json,math,os,tempfile,unittest,zipfile
from pathlib import Path
import cadquery as cq
import trimesh
import revZ_keyed_hub as z

class TestSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.original=z.source_gate()
    def test_a_source_report_is_15_parts(self):self.assertEqual(self.original['cad']['mockup_BRep_solids'],15)
    def test_b_source_report_is_no_go(self):self.assertEqual(self.original['physical_robot_release'],'NO_GO')
    def test_c_revY_sha(self):self.assertEqual(z.hash_bytes(z.SOURCE.read_bytes()),z.SHA_Y)
    def test_d_embedded_revC_sha(self):
        with zipfile.ZipFile(z.SOURCE) as q:self.assertEqual(z.hash_bytes(q.read('input/RevC_original_45part.glb')),z.SHA_C)
    def test_e_embedded_revX_sha(self):
        with zipfile.ZipFile(z.SOURCE) as q:self.assertEqual(z.hash_bytes(q.read('input/RevX_original_evidence.zip')),z.SHA_X)
    def test_f_modified_revY_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'bad.zip';b=bytearray(z.SOURCE.read_bytes());b[-60]^=1;p.write_bytes(b)
            with self.assertRaises(z.GateError):z.source_gate(p)
    def test_g_missing_source_fails(self):
        with self.assertRaises(z.GateError):z.source_gate(Path('/not/a/real/file.zip'))

class TestCAD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.p=z.parts()
    def test_a_three_parts(self):self.assertEqual(len(self.p),3)
    def test_b_positive_volumes(self):
        for a in self.p.values():self.assertGreater(a.val().Volume(),0)
    def test_c_each_single_solid(self):
        for a in self.p.values():self.assertEqual(len(a.solids().vals()),1)
    def test_d_3_pair_no_volume_overlap(self):self.assertEqual(len(z.check_mechanics(self.p)),3)
    def test_e_pulley_od(self):
        pulley=self.p['BENCH_60T_SMOOTH_PULLEY_WITH_INTEGRAL_WEB_NO_TEETH']
        bb=pulley.val().BoundingBox()
        self.assertAlmostEqual(bb.xmax-bb.xmin,z.LARGE_PULLEY_OD,places=4)
    def test_f_shaft_outer_5mm(self):
        a=self.p['BENCH_5MM_SHAFT_WITH_CANDIDATE_KEYSEAT'].val().BoundingBox()
        self.assertAlmostEqual(a.xlen,z.SHAFT_D,places=4)
    def test_g_key_dimensions(self):
        a=self.p['BENCH_RECTANGULAR_2MM_KEY_NOT_RATED'].val().BoundingBox()
        self.assertAlmostEqual(a.xlen,2.1,places=5)
        self.assertAlmostEqual(a.ylen,2.0,places=5)
        self.assertAlmostEqual(a.zlen,6.0,places=5)
    def test_h_bearing_midplane(self):self.assertEqual(z.KEY_Z+z.KEY_LENGTH/2,25.0)
    def test_i_key_not_in_unmodified_full_shaft(self):
        full=cq.Workplane('XY').circle(2.5).extrude(46).translate((0,0,2))
        v=full.intersect(self.p['BENCH_RECTANGULAR_2MM_KEY_NOT_RATED']).val().Volume()
        self.assertGreater(v,.5)
    def test_j_old_free_hub_is_rejected(self):
        legacy=(cq.Workplane('XY').circle(z.LARGE_PULLEY_OD/2).circle(10.2)
                .extrude(z.KEY_LENGTH).translate((0,0,z.KEY_Z)))
        tampered=dict(self.p);tampered['BENCH_60T_SMOOTH_PULLEY_WITH_INTEGRAL_WEB_NO_TEETH']=legacy
        with self.assertRaises(z.GateError):z.check_mechanics(tampered)
    def test_k_key_moved_radially_into_hub_fails(self):
        tampered=dict(self.p);key_name='BENCH_RECTANGULAR_2MM_KEY_NOT_RATED'
        tampered[key_name]=self.p[key_name].translate((.30,0,0))
        with self.assertRaises(z.GateError):z.check_mechanics(tampered)
    def test_l_key_moved_tangentially_into_hub_fails(self):
        tampered=dict(self.p);key_name='BENCH_RECTANGULAR_2MM_KEY_NOT_RATED'
        tampered[key_name]=self.p[key_name].translate((0,.25,0))
        with self.assertRaises(z.GateError):z.check_mechanics(tampered)
    def test_m_uncut_shaft_fails(self):
        tampered=dict(self.p);tampered['BENCH_5MM_SHAFT_WITH_CANDIDATE_KEYSEAT']=(
            cq.Workplane('XY').circle(2.5).extrude(46).translate((0,0,2)))
        with self.assertRaises(z.GateError):z.check_mechanics(tampered)
    def test_n_missing_key_fails(self):
        t=dict(self.p);t.pop('BENCH_RECTANGULAR_2MM_KEY_NOT_RATED')
        with self.assertRaises(z.GateError):z.check_mechanics(t)
    def test_o_nonpositive_pulley_fails(self):
        t=dict(self.p);t['BENCH_60T_SMOOTH_PULLEY_WITH_INTEGRAL_WEB_NO_TEETH']=cq.Workplane('XY').box(0.001,0.001,0.001)
        with self.assertRaises(z.GateError):z.check_mechanics(t)

class TestLoads(unittest.TestCase):
    def test_a_zero(self):self.assertEqual(z.illustrative_key_load(0)['illustrative_avg_key_shear_n_per_mm2'],0)
    def test_b_gt0(self):self.assertAlmostEqual(z.illustrative_key_load(.184)['illustrative_avg_key_shear_n_per_mm2'],15.64,places=7)
    def test_c_output_ratio(self):self.assertAlmostEqual(z.illustrative_key_load(.184)['hypothetical_output_torque_nm'],.4692)
    def test_d_bad_neg(self):
        with self.assertRaises(z.GateError):z.illustrative_key_load(-1)
    def test_e_bad_nonfinite(self):
        with self.assertRaises(z.GateError):z.illustrative_key_load(float('nan'))
    def test_f_bad_eff(self):
        for val in (0,-.2,1.01,float('inf')):
            with self.subTest(eff=val),self.assertRaises(z.GateError):z.illustrative_key_load(.1,val)
    def test_g_unknown_strong(self):self.assertTrue(z.illustrative_key_load(.184)['unknown_key_material_and_proof_strength'])

class TestBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.directory=Path(cls.tmp.name)
        cls.record=z.build(out=cls.directory)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_a_output_three_step(self):self.assertEqual(len(list(self.directory.glob('*.step'))),3)
    def test_b_output_three_stl(self):self.assertEqual(len(list(self.directory.glob('*.stl'))),3)
    def test_c_step_import_solid(self):
        for file in self.directory.glob('*.step'):
            model=cq.importers.importStep(str(file))
            self.assertEqual(len(model.solids().vals()),1)
            self.assertGreater(model.val().Volume(),.1)
    def test_d_glb_three_nodes(self):
        s=trimesh.load(str(self.directory/'BENCH_KEYED_YAW_HUB_THREE_PARTS_NOT_FOR_ROBOT.glb'),force='scene',process=False)
        self.assertEqual(len(s.geometry),3)
    def test_e_no_real_teeth(self):self.assertFalse(self.record['real_gt2_pulley_teeth_modelled'])
    def test_f_motor_uncoupled(self):self.assertFalse(self.record['motor_to_drive_shaft_coupler_verified'])
    def test_g_yaw_uncoupled(self):self.assertFalse(self.record['supported_yaw_shaft_to_actual_robot_coupled'])
    def test_h_machining_not_authorized(self):self.assertFalse(self.record['real_robot_manufacture_authorized'])
    def test_i_power_off(self):self.assertFalse(self.record['energization_authorized'])
    def test_j_physical_no_go(self):self.assertEqual(self.record['physical_robot_release'],'NO_GO')
    def test_k_json_roundtrip(self):
        obj=json.loads((self.directory/'REV_Z_KEYED_HUB_GATE.json').read_text())
        self.assertEqual(obj['cad_parts'],3)
        self.assertEqual(obj['physical_robot_release'],'NO_GO')
    def test_l_report_stable(self):
        # Byte-identical semantic JSON regeneration, STEP headers are OS-dependent.
        with tempfile.TemporaryDirectory() as d:
            z.build(out=d)
            self.assertEqual((self.directory/'REV_Z_KEYED_HUB_GATE.json').read_bytes(),
                             (Path(d)/'REV_Z_KEYED_HUB_GATE.json').read_bytes())

if __name__=='__main__':unittest.main()