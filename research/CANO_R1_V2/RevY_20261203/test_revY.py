"""Rev Y anti-overclaim and CAD/beam independent verification suite."""
import json, math, tempfile, unittest, zipfile
from pathlib import Path
import cadquery as cq
import trimesh
import revY_dual_support as y

class TestOriginalEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.upstream=y.source_gate()
    def test_pinned_original_source_zip(self):self.assertEqual(y.digest(y.SRC_X),y.SHA_X)
    def test_pinned_original_source_glb(self):self.assertEqual(y.digest(y.SRC_C),y.SHA_C)
    def test_original_zip_crc(self):
        with zipfile.ZipFile(y.SRC_X) as z:self.assertIsNone(z.testzip())
    def test_upstream_16_force_screens(self):self.assertEqual(len(self.upstream['force_cases']),16)
    def test_original_motor_power_false(self):self.assertIs(self.upstream['robot_energization_authorized'],False)
    def test_corrupt_zip_source_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.zip';p.write_bytes(y.SRC_X.read_bytes()+b'!')
            with self.assertRaises(y.GateError):y.source_gate(path_x=p)
    def test_corrupt_mesh_source_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.glb';p.write_bytes(y.SRC_C.read_bytes()+b'!')
            with self.assertRaises(y.GateError):y.source_gate(path_c=p)
    def test_invalid_archive_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.zip';p.write_bytes(b'not a zip')
            with self.assertRaises(y.GateError):y.source_gate(path_x=p)

class TestBeamPhysics(unittest.TestCase):
    def test_midpoint_reactions_each_half(self):
        a=y.react_midspan(48.24216255912422)
        self.assertAlmostEqual(a['lower_bearing_n'],a['upper_bearing_n'],places=10)
        self.assertAlmostEqual(a['lower_bearing_n'],24.12108127956211)
    def test_equilibrium_sums_and_moments_all_16(self):
        upstream=y.source_gate()
        for case in upstream['force_cases']:
            with self.subTest(motor=case['motor'],kind=case['torque_case'],slack=case['slack_tension_n_assumed']):
                F=case['motor_pulley_radial_n_screen']
                m=y.react_midspan(F)
                self.assertAlmostEqual(m['lower_bearing_n']+m['upper_bearing_n'],F,places=10)
                self.assertAlmostEqual(m['upper_bearing_n']*27,F*13.5,places=9)
    def test_unequal_support_reaction_ratio(self):
        a=y.react_midspan(100,z_n=20,low=10,high=40)
        self.assertAlmostEqual(a['lower_bearing_n'],100*20/30)
        self.assertAlmostEqual(a['upper_bearing_n'],100*10/30)
    def test_overhung_signed_equilibrium(self):
        a=y.react_overhung(48.24216255912422,overhang_mm=10,span_mm=27)
        self.assertAlmostEqual(a['near_bearing_n']+a['far_bearing_signed_n'],48.24216255912422)
        self.assertLess(a['far_bearing_signed_n'],0)
    def test_real_reduction_is_63point5_pct(self):
        m=y.react_midspan(48.24216255912422);o=y.react_overhung(48.24216255912422)
        self.assertAlmostEqual(100*(1-m['lower_bearing_n']/o['near_bearing_n']),63.5135135135)
    def test_bending_mid_less_than_overhung_in_scenario(self):
        F=48.24216255912422
        self.assertLess(y.react_midspan(F)['maximum_shaft_bending_nmm'],y.react_overhung(F)['maximum_shaft_bending_nmm'])
    def test_invalid_midpoint_outside_rejected(self):
        for z in (11.5,38.5,-10,100):
            with self.subTest(z=z),self.assertRaises(y.GateError):y.react_midspan(10,z_n=z)
    def test_negative_force_rejected(self):
        for fn in (y.react_midspan,y.react_overhung,y.shaft_model_what_if):
            with self.subTest(fn=fn),self.assertRaises(y.GateError):fn(-1)
    def test_nonfinite_force_rejected(self):
        for fn in (y.react_midspan,y.react_overhung,y.shaft_model_what_if):
            with self.subTest(fn=fn),self.assertRaises(y.GateError):fn(float('nan'))
    def test_zero_force_and_no_false_load(self):
        self.assertEqual(y.react_midspan(0)['lower_bearing_n'],0)
        self.assertEqual(y.react_overhung(0)['near_bearing_n'],0)
    def test_zero_span_rejected(self):
        with self.assertRaises(y.GateError):y.react_overhung(10,span_mm=0)
    def test_illustrative_shaft_properties_not_certification(self):
        d=y.shaft_model_what_if(48.24)
        self.assertFalse(d['qualified_fatigue_design'])
        self.assertFalse(d['validated_material_property'])
        self.assertGreater(d['illustrative_max_bending_stress_n_mm2'],0)
    def test_invalid_youngs_modulus_rejected(self):
        with self.assertRaises(y.GateError):y.shaft_model_what_if(20,E_n_mm2=0)

class TestCad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models=y.assembly()
        cls.root=Path(y.ROOT)/'output'
    def test_fifteen_reference_solids(self):self.assertEqual(len(self.models),15)
    def test_four_post_standoffs(self):self.assertEqual(sum('POST_DUMMY' in s for s in self.models),4)
    def test_four_625_envelopes(self):self.assertEqual(sum('625_OUTER' in s for s in self.models),4)
    def test_all_positive_one_solid(self):
        for name,(obj,pos) in self.models.items():
            with self.subTest(name=name):
                self.assertEqual(len(obj.solids().vals()),1)
                self.assertGreater(obj.val().Volume(),0)
    def test_bearing_ring_dimensions(self):
        b=y.bearing_envelope().val().BoundingBox()
        self.assertAlmostEqual(b.xlen,16,places=6)
        self.assertAlmostEqual(b.zlen,5,places=6)
    def test_original_reference_pulley_od(self):
        for s,expect in [('YAW_60T_SMOOTH_OD_NO_TEETH',y.LARGE_OD),('DRIVE_20T_SMOOTH_OD_NO_TEETH',y.SMALL_OD)]:
            self.assertAlmostEqual(self.models[s][0].val().BoundingBox().xlen,expect,places=5)
    def test_belt_force_between_bearings(self):
        self.assertLess(y.LOWER_BEARING_Z,y.BELT_CENTER_Z)
        self.assertLess(y.BELT_CENTER_Z,y.UPPER_BEARING_Z)
        self.assertAlmostEqual((y.LOWER_BEARING_Z+y.UPPER_BEARING_Z)/2,y.BELT_CENTER_Z)
    def test_wheel_no_interference_with_frames(self):
        self.assertEqual(len(y.collision_audit(self.models)),12)
    def test_deliberate_wheel_frame_collision_fails(self):
        bad=dict(self.models)
        # A smooth pulley moved down into bottom plate must be detected.
        part,xyz=bad['YAW_60T_SMOOTH_OD_NO_TEETH']
        bad['YAW_60T_SMOOTH_OD_NO_TEETH']=(part.translate((0,0,-20)),xyz)
        with self.assertRaises(y.GateError):y.collision_audit(bad)
    def test_source_glb_45_meshes(self):
        sc=trimesh.load(str(y.SRC_C),force='scene',process=False)
        self.assertEqual(len(sc.geometry),45)
    def test_exported_step_readback(self):
        for n in ['BENCH_DUAL625_LOWER_BASE','BENCH_DUAL625_UPPER_BRIDGE','YAW_60T_SMOOTH_OD_NO_TEETH']:
            p=self.root/(n+'.step')
            self.assertTrue(p.exists(),str(p))
            obj=cq.importers.importStep(str(p))
            self.assertEqual(len(obj.solids().vals()),1)
            self.assertGreater(obj.val().Volume(),0)
    def test_exported_glb_nodes(self):
        sc=trimesh.load(str(self.root/'BENCH_DUAL_625_15_NODE_NOT_FOR_ROBOT.glb'),force='scene',process=False)
        self.assertEqual(len(sc.geometry),15)

class TestSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((y.ROOT/'output/REV_Y_DUAL625_LOAD_GATE.json').read_text())
    def test_release_no_go(self):self.assertEqual(self.data['physical_robot_release'],'NO_GO')
    def test_motor_power_blocked(self):self.assertIs(self.data['robot_energization_authorized'],False)
    def test_bench_power_blocked(self):self.assertIs(self.data['bench_rig_power_allowed'],False)
    def test_no_manufacturing_robot_parts(self):self.assertIs(self.data['manufacture_as_load_bearing_robot_components'],False)
    def test_real_gt2_teeth_not_claimed(self):self.assertFalse(self.data['cad']['real_GT2_teeth'])
    def test_real_coupler_not_claimed(self):self.assertFalse(self.data['cad']['real_motor_coupler'])
    def test_real_hub_not_claimed(self):self.assertFalse(self.data['cad']['real_yaw_positive_torque_hub'])
    def test_actual_bearing_fit_not_claimed(self):self.assertFalse(self.data['cad']['real_bearing_fit_or_fastener_clamping'])
    def test_source_sha_anchored(self):self.assertEqual(self.data['original_sources_sha256']['RevX_zip'],y.SHA_X)
    def test_scenario_receipts_and_no_approval(self):
        self.assertEqual(len(self.data['force_cases']),16)
        for case in self.data['force_cases']:
            self.assertTrue(case['not_measured_or_qualified'])
            self.assertFalse(case['illustrative_shaft']['qualified_fatigue_design'])
    def test_catalog_static_rating_does_not_release(self):
        self.assertGreater(self.data['bearing_layout']['nominal_skf_625_2rs1_static_C0_n'],100)
        self.assertEqual(self.data['mechanical_release'],'NO_GO')

if __name__=='__main__':unittest.main()