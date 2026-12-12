import json,math,shutil,tempfile,unittest
from pathlib import Path
import numpy as np
import trimesh
from triangle_geom import tri_tri_sq,point_triangle_sq,segment_segment_sq
from revP_continuous import BVH,box_sq,radial_bound,rotation,rotate_box,rotate_points,bvh_swept_test,sweep_pair
from revP_continuous_broad import continuum_box_gate
from revP_report import build, SOURCE,WSEG_FILES
from revO_adjacent_gate import load_source
from revL_4dof import PIVOTS_MM

HERE=Path(__file__).parent

class RevPGeometryTests(unittest.TestCase):
    def test_triangle_planar_parallel_distance(self):
        a=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        b=a+np.array([0.,0.,2.])
        self.assertAlmostEqual(tri_tri_sq(a,b),4.,places=10)
    def test_triangle_crosses_plane_in_middle(self):
        # Crosses triangle interior with edge endpoints on opposite sides.
        a=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        b=np.array([[.2,.2,-1.],[.2,.2,1.],[.5,.2,.5]])
        self.assertAlmostEqual(tri_tri_sq(a,b),0.,places=10)
    def test_triangle_coplanar_overlap(self):
        a=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        b=np.array([[.2,.2,0.],[.6,.2,0.],[.2,.6,0.]])
        self.assertAlmostEqual(tri_tri_sq(a,b),0.,places=10)
    def test_triangle_edge_to_edge(self):
        a=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        b=np.array([[2.,0.,0.],[3.,0.,0.],[2.,1.,0.]])
        self.assertAlmostEqual(tri_tri_sq(a,b),1.,places=10)
    def test_segment_crosses(self):
        self.assertAlmostEqual(segment_segment_sq(np.array([0.,0.,0.]),np.array([2.,0.,0.]),
            np.array([1.,-1.,0.]),np.array([1.,1.,0.])),0.,places=10)
    def test_swept_aabb_is_conservative_for_corners(self):
        lo=np.array([-2.,-3.,-4.]);hi=np.array([4.,5.,6.]);pivot=np.array([1.,2.,1.])
        for axis in (0,1):
            for amin,amax in [(-2.5,0.9),(-0.2,0.3),(0.15,0.21)]:
                mid=(amin+amax)/2;delta=(amax-amin)/2
                p,q=rotate_box(lo,hi,pivot,rotation(axis,mid))
                motion=radial_bound(lo,hi,pivot,axis)*delta
                if axis==0:p[:2]-=motion;q[:2]+=motion
                else:p[[0,2]]-=motion;q[[0,2]]+=motion
                corners=np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
                for theta in np.linspace(amin,amax,17):
                    actual=rotate_points(corners,pivot,rotation(axis,float(theta)))
                    self.assertTrue(np.all(actual.min(axis=0)>p-1e-9))
                    self.assertTrue(np.all(actual.max(axis=0)<q+1e-9))
    def test_synthetic_disjoint_full_angle_pass(self):
        a=trimesh.creation.box([.4,.4,.4]);b=trimesh.creation.box([.4,.4,.4]);b.apply_translation([5.,0.,0.])
        self.assertTrue(sweep_pair(a,b,0,np.zeros(3),-10,10,10,150)['whole_angle_model_proven_triangle_nonintersection'])
    def test_synthetic_collision_mid_angle_fails_closed(self):
        # B passes through A at 45 degrees though endpoints do not collide.
        a=trimesh.creation.box([.4,.4,.4]);a.apply_translation([math.sqrt(2),math.sqrt(2),0.])
        b=trimesh.creation.box([.4,.4,.4]);b.apply_translation([2.,0.,0.])
        r=sweep_pair(a,b,0,np.zeros(3),0,90,12,200)
        self.assertFalse(r['whole_angle_model_proven_triangle_nonintersection']);self.assertGreater(r['unresolved_intervals'],0)
    def test_synthetic_self_collision_fails_closed(self):
        a=trimesh.creation.box([1,1,1]);r=sweep_pair(a,a,0,np.zeros(3),0,0,4,100)
        self.assertFalse(r['whole_angle_model_proven_triangle_nonintersection'])
    def test_synthetic_interval_broadphase_finds_intermittent_overlap(self):
        a=trimesh.creation.box([.4,.4,.4]);a.apply_translation([math.sqrt(2),math.sqrt(2),0.])
        b=trimesh.creation.box([.4,.4,.4]);b.apply_translation([2.,0.,0.])
        self.assertFalse(continuum_box_gate(a,b,0,np.zeros(3),0,90)['certified_aabb_separated'])
    def test_invalid_sweep_angles_rejected(self):
        a=trimesh.creation.box([1,1,1]);b=trimesh.creation.box([1,1,1])
        for start,end in [(float('nan'),10.),(20.,10.)]:
            with self.assertRaises(ValueError):sweep_pair(a,b,1,np.zeros(3),start,end)
    def test_genuine_source_small_clamp_full_domain(self):
        m=load_source(HERE/SOURCE)
        r=sweep_pair(m['upper']['upper_top_clamp_revB'],m['forearm']['forearm'],2,PIVOTS_MM[2],-145,0,14,1000)
        self.assertTrue(r['whole_angle_model_proven_triangle_nonintersection'])
        self.assertEqual(r['physical_release'],'NO_GO')

class RevPReportTests(unittest.TestCase):
    def test_real_report_exact_inventory_and_status(self):
        report=json.loads((HERE/'REV_P_REPORT.json').read_text())
        self.assertEqual(report['total_adjacent_source_part_pairs'],210)
        self.assertEqual((report['interval_box_separated_pairs'],report['interval_triangle_separated_pairs']),(200,10))
        self.assertTrue(report['all_210_adjacent_source_part_pairs_model_separated'])
        self.assertEqual(report['physical_release'],'NO_GO')
        self.assertFalse(report['motor_command_allowed'])
    def test_real_report_two_new_pairs_not_in_revO_one_degree(self):
        p=json.loads((HERE/'REV_P_REPORT.json').read_text())
        names={x['key'] for x in p['triangle_pass']}
        self.assertIn('upper_top_clamp_revB__forearm',names)
        self.assertIn('upper_bottom_clamp_revB__forearm',names)
    def test_report_readback_against_source_and_receipts(self):
        with tempfile.TemporaryDirectory() as d:
            p=build(HERE/SOURCE,HERE/'receipts',Path(d)/'report.json')
            self.assertTrue(p['all_210_adjacent_source_part_pairs_model_separated'])
    def test_report_corrupt_source_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.glb';p.write_bytes((HERE/SOURCE).read_bytes()[:-1])
            with self.assertRaises(ValueError):build(p,HERE/'receipts',Path(d)/'report.json')
    def test_report_missing_sixth_segment_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)/'receipts';shutil.copytree(HERE/'receipts',r)
            (r/WSEG_FILES[-1]).unlink()
            with self.assertRaises(FileNotFoundError):build(HERE/SOURCE,r,Path(d)/'report.json')
    def test_report_faked_positive_physical_release_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)/'receipts';shutil.copytree(HERE/'receipts',r)
            file=r/'RESULT_base__yaw.json';v=json.loads(file.read_text());v['physical_release']='GO';file.write_text(json.dumps(v))
            with self.assertRaises(ValueError):build(HERE/SOURCE,r,Path(d)/'report.json')
    def test_report_discontinuous_wrist_angular_coverage_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)/'receipts';shutil.copytree(HERE/'receipts',r)
            file=r/WSEG_FILES[2];v=json.loads(file.read_text());v['angular_range_deg'][0]=-29.8;file.write_text(json.dumps(v))
            with self.assertRaises(ValueError):build(HERE/SOURCE,r,Path(d)/'report.json')
    def test_report_new_unverified_extra_candidate_receipt_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)/'receipts';shutil.copytree(HERE/'receipts',r)
            (r/'RESULT_FAKE_PAIR.json').write_text('{}')
            with self.assertRaises(ValueError):build(HERE/SOURCE,r,Path(d)/'report.json')

if __name__=='__main__':unittest.main()