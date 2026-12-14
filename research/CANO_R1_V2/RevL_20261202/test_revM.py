import hashlib
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

from revM_ground_gate import (load_hulls, segment_minimum, compose_bounds,
                              lower_bound_link, exact_pose_height, check_limits,
                              known_original_failure, PROPOSED_LIMITS_DEG,
                              OLD_LIMITS_DEG, PIVOTS_XZ_MM, GROUPS)
from revH_screen import classify

SRC=Path(__file__).parent/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'

class GroundGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=load_hulls(SRC)
    def test_01_source(self):
        self.assertEqual(self.data['original_mesh_count'],45)
        self.assertEqual(self.data['excluded_count'],10)
    def test_02_root_yaw_static(self):
        self.assertGreater(self.data['yaw_min_z_mm'],30)
    def test_03_ground_plane_reference(self):
        self.assertAlmostEqual(self.data['base_min_z_mm'],0,places=4)
    def test_04_safe_domain_min_10mm(self):
        r=check_limits(SRC)
        self.assertEqual(r['mathematical_ground_gate'],'PASS')
        self.assertGreater(r['mathematical_model_ground_lower_z_mm'],10)
    def test_05_legacy_witness(self):
        r=known_original_failure(SRC)
        self.assertTrue(r['legacy_domain_floor_violation'])
        self.assertLess(r['lowest_moving_link_mm'],-180)
    def test_06_legacy_range_fails(self):
        r=check_limits(SRC,OLD_LIMITS_DEG)
        self.assertEqual(r['mathematical_ground_gate'],'FAIL')
    def test_07_shoulder_36_fails_conservative_gate(self):
        limits={k:list(v) for k,v in PROPOSED_LIMITS_DEG.items()}
        limits['shoulder'][1]=36.
        self.assertEqual(check_limits(SRC,limits)['mathematical_ground_gate'],'FAIL')
    def test_08_shoulder_34_not_10mm_certified(self):
        limits={k:list(v) for k,v in PROPOSED_LIMITS_DEG.items()}
        limits['shoulder'][1]=34.
        self.assertEqual(check_limits(SRC,limits)['mathematical_ground_gate'],'FAIL')
    def test_09_trig_quarter(self):
        self.assertAlmostEqual(segment_minimum(1.,0.,(-90.,90.)),-1,places=12)
    def test_10_full_arc(self):
        self.assertAlmostEqual(segment_minimum(3.,4.,(-260.,122.)),-5.,places=12)
    def test_11_angle_interval_validation(self):
        with self.assertRaises(ValueError):segment_minimum(1.,0.,(1.,-1.))
    def test_12_nonfinite_angle(self):
        with self.assertRaises(ValueError):segment_minimum(1.,0.,(float('nan'),2.))
    def test_13_bad_limit(self):
        limits={k:list(v) for k,v in PROPOSED_LIMITS_DEG.items()};limits['wrist']=[-100,90]
        with self.assertRaises(ValueError):check_limits(SRC,limits)
    def test_14_missing_limit(self):
        limits={k:v for k,v in PROPOSED_LIMITS_DEG.items() if k!='yaw'}
        with self.assertRaises(ValueError):check_limits(SRC,limits)
    def test_15_bad_source_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            x=Path(tmp)/'wrong.glb';x.write_bytes(SRC.read_bytes()+b'bad')
            with self.assertRaises(ValueError):load_hulls(x)
    def test_16_missing_source(self):
        with self.assertRaises(ValueError):load_hulls('/tmp/missing__r1_source__987654.glb')
    def test_17_positional_math_vs_direct_3D_transform_100_cases(self):
        rng=np.random.default_rng(2324)
        scene=trimesh.load(str(SRC),force='scene',process=False)
        by_group={i:[] for i in (1,2,3)}
        for node in scene.graph.nodes_geometry:
            kind=classify(node)
            if kind.startswith('EXCLUDE_') or kind=='FIXED_OR_YAW':continue
            i=GROUPS[kind];T,g=scene.graph[node]
            by_group[i].append(trimesh.transform_points(scene.geometry[g].vertices,T))
        for k in by_group:by_group[k]=np.concatenate(by_group[k])
        for _ in range(100):
            q=rng.uniform([-25.,-145.,-90.],[32.,0.,90.])
            for k in (1,2,3):
                vertices=by_group[k].copy()
                for j in range(k,0,-1):
                    a=math.radians(q[j-1]);c,s=math.cos(a),math.sin(a)
                    rot=np.array([[c,0,s],[0,1,0],[-s,0,c]])
                    pivot=np.array([PIVOTS_XZ_MM[j-1,0],0.,PIVOTS_XZ_MM[j-1,1]])
                    vertices=(vertices-pivot)@rot.T+pivot
                self.assertAlmostEqual(vertices[:,2].min(),exact_pose_height(k,self.data['hulls'][k],q),places=8)
    def test_18_lower_bounds_1000_random_poses(self):
        rng=np.random.default_rng(990)
        limit=PROPOSED_LIMITS_DEG
        lowers=[lower_bound_link(k,self.data['hulls'][k],limit) for k in (1,2,3)]
        for _ in range(1000):
            q=rng.uniform([-25.,-145.,-90.],[32.,0.,90.])
            for k in (1,2,3):
                self.assertGreaterEqual(exact_pose_height(k,self.data['hulls'][k],q)+1e-10,lowers[k-1])
    def test_19_trig_bound_is_never_above_discrete_arc_samples(self):
        rng=np.random.default_rng(921)
        for _ in range(100):
            dx,dz=rng.uniform(-200,200,2);lo=rng.uniform(-400,0);hi=rng.uniform(0,400)
            bound=segment_minimum(dx,dz,(lo,hi))
            samples=np.linspace(lo,hi,101)*math.pi/180
            val=np.min(dz*np.cos(samples)-dx*np.sin(samples))
            self.assertLessEqual(bound,val+1e-9)
    def test_20_incorrect_approval_not_possible(self):
        r=check_limits(SRC)
        self.assertEqual(r['physical_movement_release'],'NO_GO')
        self.assertTrue(len(r['missing'])>=5)
    def test_21_nan_required_clearance(self):
        with self.assertRaises(ValueError):check_limits(SRC,require_clearance_mm=float('nan'))
    def test_22_correlated_bounds_conservative(self):
        self.assertEqual(compose_bounds([-25,32],[-145,0],[-90,90]),((-25,32),(-170,32),(-260,122)))
    def test_23_unsafe_pose_not_in_proposed_domain(self):
        self.assertGreater(100,PROPOSED_LIMITS_DEG['shoulder'][1])
    def test_24_revL_scan_samples_safe_shoulder_range(self):
        import revL_4dof as L
        m=L.build_model(SRC)
        r=L.scan(m,n=512,seed=123)
        for w in r['worst_cases'].values():
            if w is not None:
                self.assertLessEqual(w['joint_q_deg'][1],32.)
                self.assertGreaterEqual(w['joint_q_deg'][1],-25.)

if __name__=='__main__':unittest.main(verbosity=2)