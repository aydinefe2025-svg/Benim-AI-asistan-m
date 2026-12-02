import hashlib
import json
import math
import tempfile
from pathlib import Path
import unittest
import numpy as np
import trimesh
import revL_4dof as L

SRC=Path(__file__).parent/'SOURCE_CAD/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'

class TestGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=L.build_model(SRC)
        cls.m18=L.build_model(SRC,18.)
    def test_source_exact_hash(self):self.assertEqual(hashlib.sha256(SRC.read_bytes()).hexdigest(),L.EXPECTED_SHA)
    def test_bodies_four(self):self.assertEqual(len(self.m['bodies']),4)
    def test_source_excludes_ten_proxy_and_shims(self):self.assertEqual(len(self.m['excluded']),10)
    def test_source_excludes_base_from_dynamic(self):self.assertNotIn('base',sum([b['parts'] for b in self.m['bodies']],[]))
    def test_exact_scenario_mass_no_motors(self):self.assertAlmostEqual(self.m['mass_kg_total_scenario']*1000,165.360499059314,places=8)
    def test_motor_mass_added_four(self):self.assertAlmostEqual((self.m18['mass_kg_total_scenario']-self.m['mass_kg_total_scenario'])*1000,72.,places=8)
    def test_motor_parent_mass_distribution(self):
        self.assertAlmostEqual((self.m18['bodies'][0]['mass_kg']-self.m['bodies'][0]['mass_kg'])*1000,18,places=6)
        self.assertAlmostEqual((self.m18['bodies'][1]['mass_kg']-self.m['bodies'][1]['mass_kg'])*1000,18,places=6)
        self.assertAlmostEqual((self.m18['bodies'][2]['mass_kg']-self.m['bodies'][2]['mass_kg'])*1000,18,places=6)
        self.assertAlmostEqual(self.m18['bodies'][3]['mass_kg'],self.m['bodies'][3]['mass_kg'],places=10)
    def test_payload_added_at_grip(self):
        v=L.build_model(SRC,0,25)
        self.assertAlmostEqual((v['mass_kg_total_scenario']-self.m['mass_kg_total_scenario'])*1000,25,places=8)
        self.assertAlmostEqual((v['bodies'][3]['mass_kg']-self.m['bodies'][3]['mass_kg'])*1000,25,places=8)
    def test_eigh_positive(self):
        for b in self.m['bodies']:
            self.assertTrue(np.all(np.linalg.eigvalsh(b['I_center_kg_m2'])>=-1e-11))
    def test_invalid_glb_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'altered.glb';f.write_bytes(SRC.read_bytes()[:1000])
            with self.assertRaisesRegex(ValueError,'hash mismatch'):L.build_model(f)
    def test_invalid_negative_motor_mass(self):
        with self.assertRaises(ValueError):L.build_model(SRC,-1)
    def test_invalid_nan_payload(self):
        with self.assertRaises(ValueError):L.build_model(SRC,0,float('nan'))
    def test_invalid_zero_density(self):
        with self.assertRaises(ValueError):L.build_model(SRC,0,0,0)
    def test_invalid_box_mass(self):
        with self.assertRaises(ValueError):L.point_component(0,np.zeros(3),'motor')
    def test_box_inertia_nonnegative(self):
        c=L.point_component(.018,np.zeros(3),'motor',L.SERVO_BOX_MM)
        self.assertGreater(np.linalg.eigvalsh(c['I_com_kg_m2']).min(),0)

class TestDynamics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.m=L.build_model(SRC,servo_mass_g=18,payload_g=10)
    def test_rest_positions_exact(self):
        piv,c,ori,axes=L.frame(self.m,np.zeros(4))
        np.testing.assert_allclose(piv,L.PIVOTS_MM/1000,rtol=0,atol=1e-15)
        for b,x in zip(self.m['bodies'],c):np.testing.assert_allclose(x,b['center_rest_m'],atol=1e-15)
    def test_yaw_rotation_changes_xy_not_z(self):
        _,c,_,_=L.frame(self.m,np.array([.7,0,0,0]))
        for b,x in zip(self.m['bodies'],c):self.assertAlmostEqual(float(x[2]),float(b['center_rest_m'][2]),places=12)
    def test_yaw_always_zero_gravity(self):
        for i in range(10):
            q=np.random.default_rng(i).uniform(-1,1,4)
            _,g,_=L.joint_properties(self.m,q)
            self.assertAlmostEqual(float(g[0]),0,places=12)
    def test_gravity_is_potential_gradient(self):
        q=np.array([.24,.5,-1.,.18]);_,g,_=L.joint_properties(self.m,q)
        for k in range(4):
            h=2e-6;d=np.zeros(4);d[k]=h
            fd=(L.potential_energy(self.m,q+d)-L.potential_energy(self.m,q-d))/(2*h)
            self.assertAlmostEqual(g[k],fd,delta=1e-8)
    def test_mass_matrix_symmetric(self):
        rng=np.random.default_rng(33)
        for i in range(10):
            q=rng.uniform(-1,1,4);M,_,_=L.joint_properties(self.m,q)
            np.testing.assert_allclose(M,M.T,atol=1e-14)
    def test_mass_matrix_positive(self):
        for i in range(12):
            q=np.random.default_rng(i).uniform(-1,1,4)
            self.assertGreater(np.linalg.eigvalsh(L.joint_properties(self.m,q)[0]).min(),0)
    def test_energy_finite_difference_speeds(self):
        q=np.array([.27,.5,-.45,.3]); dq=np.array([.43,-.66,.82,-.34]);h=1e-6
        _,p,o,_=L.frame(self.m,q);_,pp,op,_=L.frame(self.m,q+h*dq);_,pm,om,_=L.frame(self.m,q-h*dq)
        independent=0
        for b,x,y,co,cp,cm in zip(self.m['bodies'],pp,pm,o,op,om):
            v=(x-y)/(2*h)
            # orientation matrix derivative, instantaneous spatial skew Omega = dR R^T
            dR=(cp-cm)/(2*h)
            W=dR@co.T
            omega=np.array([(W[2,1]-W[1,2])/2,(W[0,2]-W[2,0])/2,(W[1,0]-W[0,1])/2])
            I=co@b['I_center_kg_m2']@co.T
            independent+=.5*b['mass_kg']*float(v@v)+.5*float(omega@I@omega)
        self.assertAlmostEqual(independent,L.kinetic_energy(self.m,q,dq),delta=3e-11)
    def test_zero_speed_zero_coriolis(self):
        np.testing.assert_allclose(L.coriolis(self.m,[.2,.1,-.2,.4],[0,0,0,0]),0,atol=0)
    def test_zero_accel_no_speed_equals_gravity(self):
        q=[.1,.2,-.3,.4];_,g,_=L.joint_properties(self.m,q)
        np.testing.assert_allclose(L.inverse_dynamics(self.m,q,[0]*4,[0]*4),g,atol=1e-13)
    def test_mass_momentum_energy_identity(self):
        rng=np.random.default_rng(113)
        for i in range(6):
            q=rng.uniform(-.5,.5,4);dq=rng.uniform(-1,1,4)
            # Known Lagrangian property: dq dot C(dq) = .5*dq dot (dM/dt) dot dq
            h=3e-6
            Mplus=L.joint_properties(self.m,q+h*dq)[0]
            Mminus=L.joint_properties(self.m,q-h*dq)[0]
            dMdt=(Mplus-Mminus)/(2*h)
            lhs=float(dq@L.coriolis(self.m,q,dq))
            rhs=.5*float(dq@dMdt@dq)
            self.assertAlmostEqual(lhs,rhs,delta=2e-7)
    def test_bad_state_shape_rejected(self):
        with self.assertRaises(ValueError):L.frame(self.m,[1,2,3])
        with self.assertRaises(ValueError):L.coriolis(self.m,[0]*4,[0]*3)
        with self.assertRaises(ValueError):L.inverse_dynamics(self.m,[0]*4,[0]*4,[0]*3)
    def test_bad_nan_q_rejected(self):
        with self.assertRaises(ValueError):L.frame(self.m,[0,float('nan'),0,0])
    def test_no_servo_false_hardware_ready(self):
        with tempfile.TemporaryDirectory() as t:
            r=L.run(SRC,Path(t)/'out.json',samples=3)
            self.assertEqual(r['hardware_approval'],'NO_GO')
            self.assertTrue(r['not_certified_for_power_or_motion'])
    def test_source_model_min_mass_above_target(self):
        self.assertGreater(self.m['mass_kg_total_scenario']*1000,149.536)
    def test_sample_repeatable(self):
        a=L.scan(self.m,n=5);b=L.scan(self.m,n=5)
        self.assertEqual(a,b)
    def test_sampling_not_certified_upper(self):
        s=L.scan(self.m,n=4)
        self.assertFalse(s['proven_upper_bound'])
        self.assertEqual(s['hardware_release'],'NO_GO')


class TestRevKCompatibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import revK_coupled as K
        cls.K=K
        cls.l=L.build_model(SRC)
        cls.k=K.build_model(SRC)
    def test_new_4dof_yaw_zero_matches_legacy_pitch(self):
        for i in range(10):
            q=np.random.default_rng(i+401).uniform(-.8,.8,3)
            M4,g4,_=L.joint_properties(self.l,np.r_[0.,q]);M3,g3=self.K.mass_and_gravity(self.k,q)
            np.testing.assert_allclose(M4[1:,1:],M3,atol=2e-15,rtol=0)
            np.testing.assert_allclose(g4[1:],g3,atol=2e-15,rtol=0)
    def test_new_yaw_coriolis_pitch_consistency_at_zero_yaw_rate(self):
        for i in range(4):
            r=np.random.default_rng(i+606);q=r.uniform(-.8,.8,3);dq=r.uniform(-.5,.5,3)
            C4=L.coriolis(self.l,np.r_[0.,q],np.r_[0.,dq]);C3=self.K.coriolis_vector(self.k,q,dq)
            np.testing.assert_allclose(C4[1:],C3,atol=2e-11,rtol=0)

if __name__=="__main__": unittest.main()