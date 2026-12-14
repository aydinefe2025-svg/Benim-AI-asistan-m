"""Rev N interval non-contact gate: model-only regression and adversarial tests."""
import hashlib, math, tempfile, unittest
from pathlib import Path
import numpy as np
import trimesh
from revN_collision_gate import (
    I, ia, isub, imul, trig_interval, link_world_interval, point_pose,
    load_inventory, interval_pair_gate, assess, PROPOSED_LIMITS_DEG,
    PAIRS, JOINTS, gap_axis, wrist_hull_interval, hull_refine_upper_wrist,
)
from revL_4dof import PIVOTS_MM

SOURCE=Path(__file__).parent/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
PARK={'yaw':[-120.,120.],'shoulder':[-5.,5.],'elbow':[-10.,0.],'wrist':[-10.,10.]}

class IntervalArithmeticTests(unittest.TestCase):
    def test_add(self):self.assertEqual(ia((1,2),(3,4)),(4,6))
    def test_sub(self):self.assertEqual(isub((1,2),(3,4)),(-3,-1))
    def test_mul_mixed(self):self.assertEqual(imul((-3,2),(-5,4)),(-12,15))
    def test_mul_zero(self):self.assertEqual(imul((0,0),(-1,5)),(0,0))
    def test_cos_extremum(self):
        a=trig_interval(-math.pi/4,math.pi/4,'cos')
        self.assertLessEqual(a[0],math.sqrt(.5));self.assertGreaterEqual(a[1],1)
    def test_sin_extremum(self):
        a=trig_interval(0,math.pi,'sin')
        self.assertLessEqual(a[0],0);self.assertGreaterEqual(a[1],1)
    def test_full_circle(self):
        self.assertEqual(trig_interval(-9,9,'cos'),(-1,1))
        self.assertEqual(trig_interval(-9,9,'sin'),(-1,1))
    def test_invalid_trig(self):
        for x,y in [(2,1),(math.nan,0),(0,float('inf'))]:
            with self.assertRaises(ValueError):trig_interval(x,y,'cos')
    def test_random_trig_ranges(self):
        rng=np.random.default_rng(1902)
        for _ in range(160):
            lo=rng.uniform(-7,7);hi=lo+rng.uniform(0,7)
            for f,name in ((np.sin,'sin'),(np.cos,'cos')):
                rnglo,rnghi=trig_interval(lo,hi,name)
                vals=f(np.linspace(lo,hi,51))
                self.assertGreaterEqual(float(np.min(vals))+1e-12,rnglo)
                self.assertLessEqual(float(np.max(vals))-1e-12,rnghi)
    def test_box_positive_gap(self):
        a=(np.zeros(3),np.ones(3));b=(np.array([2.,0.,0.]),np.array([3.,1.,1.]))
        self.assertGreater(float(np.max(gap_axis(a,b))),.9)
    def test_overlapping_boxes_cannot_certify(self):
        a=(np.zeros(3),np.ones(3));b=(np.zeros(3),np.ones(3))
        self.assertLessEqual(float(np.max(gap_axis(a,b))),0.)

class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.inv=load_inventory(SOURCE)
    def test_source_sha(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),self.inv['source_sha256'])
    def test_unique_group_counts(self):
        self.assertEqual(self.inv['included_count'],35)
        self.assertEqual(len(self.inv['excluded']),10)
        self.assertEqual(sum(self.inv['parts_by_link'].values()),35)
    def test_tampered_source_fails(self):
        with tempfile.TemporaryDirectory() as d:
            copy=Path(d)/'test.glb';copy.write_bytes(SOURCE.read_bytes()[:-32])
            with self.assertRaises(ValueError):load_inventory(copy)
    def test_missing_source_fails(self):
        with self.assertRaises(ValueError):load_inventory('/nonexistent/robot.glb')
    def test_fixed_base_bounds(self):
        self.assertAlmostEqual(self.inv['rest_aabb']['base'][0][2],0,places=4)
        self.assertAlmostEqual(self.inv['rest_aabb']['base'][1][2],36,places=4)
    def test_interval_contains_8_box_corners_100_poses(self):
        rng=np.random.default_rng(9901)
        limits=np.deg2rad(np.array([PROPOSED_LIMITS_DEG[j] for j in JOINTS]))
        for link in ('yaw','upper','forearm','wrist'):
            rest=self.inv['rest_aabb'][link];low,high=link_world_interval(rest,link,limits)
            corners=np.array(
                [[x,y,z] for x in (rest[0][0],rest[1][0]) for y in (rest[0][1],rest[1][1]) for z in (rest[0][2],rest[1][2])])
            for _ in range(25):
                q=rng.uniform(limits[:,0],limits[:,1])
                pts=point_pose(corners,link,q)
                self.assertTrue(np.all(pts>=low-1e-5),(link,q,pts.min(0),low))
                self.assertTrue(np.all(pts<=high+1e-5),(link,q,pts.max(0),high))
    def test_interval_subbox_contains_exact_vertices(self):
        rng=np.random.default_rng(123)
        for link in ('upper','forearm','wrist'):
            rest=self.inv['rest_aabb'][link];corners=np.array(
                [[x,y,z] for x in (rest[0][0],rest[1][0]) for y in (rest[0][1],rest[1][1]) for z in (rest[0][2],rest[1][2])])
            for _ in range(15):
                center=np.deg2rad([rng.uniform(-120,120),rng.uniform(-25,32),rng.uniform(-145,0),rng.uniform(-90,90)])
                half=np.deg2rad([rng.uniform(.1,3),rng.uniform(.1,3),rng.uniform(.1,3),rng.uniform(.1,3)])
                small=np.column_stack((center-half,center+half))
                lo,hi=link_world_interval(rest,link,small)
                for __ in range(4):
                    q=rng.uniform(small[:,0],small[:,1])
                    pts=point_pose(corners,link,q)
                    self.assertTrue(np.all(pts>=lo-1e-5) and np.all(pts<=hi+1e-5))
    def test_pose_matches_independent_homogeneous_matrix(self):
        rng=np.random.default_rng(333)
        for link_idx,link in enumerate(['yaw','upper','forearm','wrist']):
            box=self.inv['rest_aabb'][link]
            corners=np.array([[x,y,z] for x in (box[0][0],box[1][0]) for y in (box[0][1],box[1][1]) for z in (box[0][2],box[1][2])])
            for _ in range(30):
                q=rng.uniform(-1,1,size=4)
                T=np.eye(4)
                for j in range(link_idx+1):
                    axis=[0,0,1] if j==0 else [0,1,0]
                    T=T@trimesh.transformations.rotation_matrix(q[j],axis,PIVOTS_MM[j])
                original=trimesh.transform_points(corners,T)
                our=point_pose(corners,link,q)
                np.testing.assert_allclose(original,our,atol=2e-12)

class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.inv=load_inventory(SOURCE)
    def test_pair_list_nonadjacent(self):
        self.assertEqual(len(PAIRS),6)
        self.assertNotIn(('yaw','upper'),PAIRS)
    def test_invalid_depth_rejected(self):
        with self.assertRaises(ValueError):interval_pair_gate(self.inv,('base','upper'),PARK,max_depth=-1)
    def test_full_domain_all_six_nonadjacent_zero_gap(self):
        with tempfile.TemporaryDirectory() as d:
            r=assess(SOURCE,Path(d)/'out.json',max_depth=12,max_boxes=8192)
            self.assertEqual(len(r['whole_domain_proven_clear_pairs']),6)
            self.assertEqual(r['unresolved_pairs'],[])
            self.assertEqual(r['physical_release'],'NO_GO')
            self.assertFalse(r['ALL_COLLISIONS_PROVEN_ABSENT'])
    def test_full_domain_all_six_10mm_model_gap(self):
        with tempfile.TemporaryDirectory() as d:
            r=assess(SOURCE,Path(d)/'out.json',required_nonadjacent_gap_mm=10.)
            self.assertEqual(len(r['whole_domain_proven_clear_pairs']),6)
            self.assertTrue(all(x['certified_min_axis_gap_mm']>10 for x in r['pair_results']))
            self.assertEqual(r['physical_release'],'NO_GO')
            self.assertFalse(r['ALL_COLLISIONS_PROVEN_ABSENT'])
    def test_full_domain_15mm_not_proven(self):
        with tempfile.TemporaryDirectory() as d:
            r=assess(SOURCE,Path(d)/'out.json',required_nonadjacent_gap_mm=15.)
            self.assertIn(['upper','wrist'],r['unresolved_pairs'])
            self.assertEqual(r['physical_release'],'NO_GO')
    def test_untrusted_gap_is_rejected(self):
        for v in (-1.,float('nan'),float('inf'),102.):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ValueError):assess(SOURCE,Path(d)/'o.json',required_nonadjacent_gap_mm=v)
    def test_part_refinement_and_hull_documented(self):
        with tempfile.TemporaryDirectory() as d:
            r=assess(SOURCE,Path(d)/'out.json',required_nonadjacent_gap_mm=10.)
            x=next(x for x in r['pair_results'] if x['pair']==['upper','wrist'])
            self.assertEqual(x['part_pair_refinement']['total_part_pairs'],128)
            self.assertEqual(x['part_pair_refinement']['certified_clear_part_pairs'],128)
            self.assertTrue(x['convex_hull_refinement']['whole_angle_domain_certified_separated'])
            self.assertFalse(x['convex_hull_refinement']['physical_mechanical_clearance_approved'])
    def test_hull_interval_contains_independent_rotations(self):
        s=trimesh.load(str(SOURCE),force='scene',process=False)
        T,g=s.graph['wrist'];pts=trimesh.transform_points(s.geometry[g].vertices,T)
        er=(-2.53,0.);wr=(-1.5707963267948966,1.5707963267948966)
        lo,hi=wrist_hull_interval(pts,er,wr)
        rng=np.random.default_rng(908)
        for _ in range(150):
            elbow=rng.uniform(*er);wrist=rng.uniform(*wr)
            T1=trimesh.transformations.rotation_matrix(elbow,[0,1,0],PIVOTS_MM[2])
            T2=trimesh.transformations.rotation_matrix(wrist,[0,1,0],PIVOTS_MM[3])
            true=trimesh.transform_points(pts,T1@T2)
            self.assertTrue(np.all(true>=lo-1e-6) and np.all(true<=hi+1e-6))
    def test_hull_bad_vertices_rejected(self):
        with self.assertRaises(ValueError):wrist_hull_interval(np.ones((3,3)),(-1,1),(-1,1))

    def test_park_6_of_6_only_nonadjacent(self):
        with tempfile.TemporaryDirectory() as d:
            r=assess(SOURCE,Path(d)/'out.json',limits_deg=PARK,required_nonadjacent_gap_mm=10.)
            self.assertEqual(len(r['whole_domain_proven_clear_pairs']),6)
            self.assertEqual(r['unresolved_pairs'],[])
            self.assertEqual(r['scope'],'SIX_NONADJACENT_LINK_PAIRS_ONLY; no adjacent links, cables or servo solids')
            self.assertEqual(r['physical_release'],'NO_GO')
            self.assertFalse(r['ALL_COLLISIONS_PROVEN_ABSENT'])
            self.assertTrue(all(p['certified_min_axis_gap_mm']>0 for p in r['pair_results']))
    def test_positive_clearances_not_evidence_of_servo_clearance(self):
        r=interval_pair_gate(self.inv,('yaw','wrist'),PARK)
        self.assertTrue(r['whole_angle_domain_certified_separated'])
        self.assertTrue(r['aabb_overlap_does_not_prove_mesh_contact'])
    def test_tight_budget_fails_closed(self):
        r=interval_pair_gate(self.inv,('upper','wrist'),PROPOSED_LIMITS_DEG,max_depth=20,max_boxes=1)
        self.assertFalse(r['whole_angle_domain_certified_separated'])
        self.assertGreater(r['unresolved_subdomains'],0)
    def test_out_of_original_range_rejected(self):
        out={k:list(v) for k,v in PARK.items()};out['shoulder']=[-25,40]
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):assess(SOURCE,Path(d)/'out.json',limits_deg=out)

if __name__=='__main__':unittest.main()