import hashlib, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
import cadquery as cq
import trimesh
import revW_vendor_interface as w

class ProvenanceGate(unittest.TestCase):
    def test_source_digest_mismatch_is_known(self):
        self.assertNotEqual(w.MIRROR_SNAPSHOT_SHA256,w.PUBLISHED_HISTORICAL_SHA256)
    def test_upstream_source_is_pinned(self):
        self.assertEqual(len(w.THIRD_PARTY_GIT_BLOB_SHA1),40)
        self.assertIn('/blob/'+w.MIRROR_COMMIT+'/',w.MIRROR_URL)
    def test_actual_mirror_fixture_rejected(self):
        data=b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('CONFIG_CONTROL_DESIGN'));\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;"
        r=w.audit_untrusted_step(data)
        self.assertTrue(r['step_header_syntactically_plausible'])
        self.assertEqual(r['vendor_provenance_status'],'REJECT_SHA_MISMATCH')
        self.assertFalse(r['manufacturing_approved'])
        self.assertFalse(r['motor_power_approved'])
    def test_a_matching_hash_cannot_authorize_hardware(self):
        data=b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('CONFIG_CONTROL_DESIGN'));\nENDSEC;"
        actual=hashlib.sha256(data).hexdigest()
        r=w.audit_untrusted_step(data,expected_sha=actual)
        self.assertTrue(r['historical_digest_matches'])
        self.assertFalse(r['manufacturer_signoff'])
        self.assertFalse(r['exact_oem_source_verified'])
        self.assertEqual(r['physical_release'],'NO_GO')
    def test_step_invalid_header(self):
        self.assertFalse(w.audit_untrusted_step(b'not a STEP')['step_header_syntactically_plausible'])
    def test_parser_rejects_non_step(self):
        with self.assertRaises(w.SourceMismatch):w.parse_untrusted_step_circle_patterns(b'junk')
    def test_parser_finds_circle_centres(self):
        raw=("ISO-10303-21;\n#10=CARTESIAN_POINT('',(-8.,7.5,0.));\n#11=DIRECTION('',(0.,0.,1.));\n"
             "#12=DIRECTION('',(1.,0.,0.));\n#13=AXIS2_PLACEMENT_3D('',#10,#11,#12);\n"
             "#14=CIRCLE('',#13,0.8);\nEND-ISO-10303-21;").encode()
        x=w.parse_untrusted_step_circle_patterns(raw)
        self.assertEqual(x,[{'centre_mm':(-8.,7.5,0.),'radius_mm':.8}])
    def test_pattern_16_by_30(self):
        xx=sorted({v[0] for v in w.CANDIDATE_HOLE_CENTRES_ORIGINAL_XY})
        yy=sorted({v[1] for v in w.CANDIDATE_HOLE_CENTRES_ORIGINAL_XY})
        self.assertEqual(xx,[-8,8]);self.assertEqual(yy,[-22.5,7.5])
        self.assertEqual(yy[1]-yy[0],30)
    def test_fixture_has_centered_pattern(self):
        self.assertEqual(w.HOLE_CENTRES_BENCH_XY,[(-8,15),(8,15),(-8,-15),(8,-15)])
    def test_unknown_diam_does_not_build(self):
        with self.assertRaises(w.SourceMismatch):w.create_bench_coupon(2.3)
    def test_revV_pinned_zip(self):
        p=w.ROOT/'input/RevV_original_provenance.zip'
        self.assertEqual(w.sha256(p),w.REV_V_ARCHIVE_SHA)
    def test_corrupted_copy_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.zip';p.write_bytes(b'bad')
            self.assertNotEqual(w.sha256(p),w.REV_V_ARCHIVE_SHA)
    def test_guard_never_go(self):
        g=w.bench_guard()
        self.assertTrue(g['digest_conflict'])
        self.assertEqual(g['physical_robot_release'],'NO_GO')
        self.assertFalse(g['robot_energization_authorized'])
        for k in ('coupons_authorized_as_robot_mount','actual_servo_hole_threads_verified',
                  'vendor_spline_or_horn_fit_verified','dual_channel_hardware_emergency_stop_tested'):
            self.assertFalse(g[k])
    def test_cad_exact_three_solids(self):
        vols=[]
        for d in w.GAUGE_HOLE_DIAMETERS_MM:
            s=w.create_bench_coupon(d)
            self.assertEqual(len(s.solids().vals()),1)
            self.assertTrue(s.val().Volume()>0)
            bb=s.val().BoundingBox()
            self.assertAlmostEqual(bb.xlen,w.PLATE_X,places=6)
            self.assertAlmostEqual(bb.ylen,w.PLATE_Y,places=6)
            self.assertAlmostEqual(bb.zlen,w.PLATE_Z,places=6)
            vols.append(s.val().Volume())
        self.assertTrue(vols[0]>vols[1]>vols[2])
    def test_hole_is_real_through_cut(self):
        for diam in w.GAUGE_HOLE_DIAMETERS_MM:
            part=w.create_bench_coupon(diam)
            for x,y in w.HOLE_CENTRES_BENCH_XY:
                cylinder=cq.Workplane('XY').center(x,y).circle(diam/2*.95).extrude(w.PLATE_Z).val()
                self.assertLess(part.val().intersect(cylinder).Volume(),1e-5)
    def test_step_and_stl_import_are_positive(self):
        for d in w.GAUGE_HOLE_DIAMETERS_MM:
            name=f'BENCH_ONLY_UNVERIFIED_XL330_16x30_HOLE_D{d:.1f}'.replace('.','p')
            imported=cq.importers.importStep(str(w.OUT/(name+'.step')))
            self.assertEqual(len(imported.solids().vals()),1)
            self.assertGreater(imported.val().Volume(),600)
            mesh=trimesh.load_mesh(w.OUT/(name+'.stl'))
            self.assertTrue(mesh.is_watertight)
            self.assertTrue(mesh.is_winding_consistent)
    def test_three_glb_parts_and_json(self):
        scene=trimesh.load(str(w.OUT/'BENCH_ONLY_XL330_UNVERIFIED_HOLE_GAUGES_3_SAMPLES.glb'),force='scene')
        self.assertEqual(len(scene.graph.nodes_geometry),3)
        j=json.loads((w.OUT/'BENCH_AND_SOURCE_GATE.json').read_text())
        self.assertEqual(len(j['models']),3)
        self.assertTrue(j['digest_conflict'])
        self.assertEqual(j['physical_robot_release'],'NO_GO')
    def test_report_has_exact_source_digests(self):
        r=json.loads((w.OUT/'BENCH_AND_SOURCE_GATE.json').read_text())
        self.assertEqual(r['candidate_mirror_sha256'],w.MIRROR_SNAPSHOT_SHA256)
        self.assertEqual(r['published_historical_sha256'],w.PUBLISHED_HISTORICAL_SHA256)
    def test_vendor_cli_returns_failure_on_unpinned_step(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'fake.stp';p.write_bytes(b"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('CONFIG_CONTROL_DESIGN'));\nENDSEC;")
            run=subprocess.run([sys.executable,str(w.ROOT/'audit_vendor_step.py'),str(p)],capture_output=True,text=True)
            self.assertEqual(run.returncode,2)
            self.assertEqual(json.loads(run.stdout)['physical_release'],'NO_GO')

if __name__=='__main__':
    unittest.main()