import unittest
from diagnostic_gate import gate
VALID={'chemistry':'NMC523','cell_family':'LISHEN_18650_2Ah','current_a':1.0,'cutoff_v':3.2,'calibration_verified':True,'independent_voltage_bound_v':0.0001,'common_voltage_bound_v':0.0005,'reference_bound_ah':0.005,'other_bound_ah':0.005}
A=[4.1595,4.1068,4.0771]
class Contract(unittest.TestCase):
    def test_rejects_nonmatching_chemistry(self):
        self.assertEqual(gate(VALID|{'chemistry':'LFP'},A)['status'],'REJECT')
    def test_rejects_uncalibrated_chain(self):
        self.assertEqual(gate(VALID|{'calibration_verified':False},A)['status'],'REJECT')
    def test_rejects_unmeasured_uncertainty(self):
        self.assertEqual(gate(VALID|{'independent_voltage_bound_v':None},A)['status'],'REJECT')
    def test_rejects_loose_budget(self):
        self.assertEqual(gate(VALID|{'independent_voltage_bound_v':.001},A)['status'],'REJECT')
    def test_rejects_low_start(self):
        self.assertEqual(gate(VALID,[3.5,3.4,3.3])['status'],'REJECT')
    def test_rejects_nonfinite_or_missing_anchors(self):
        for a in ([4.15,float('nan'),4.1],[4.15,4.1]):
            self.assertEqual(gate(VALID,a)['status'],'REJECT')
    def test_rejects_wrong_protocol(self):
        for k,v in [('current_a',2.),('cutoff_v',2.5),('cell_family','other')]:
            self.assertEqual(gate(VALID|{k:v},A)['status'],'REJECT')
    def test_research_only_and_exact_interval(self):
        r=gate(VALID,A)
        self.assertEqual(r['status'],'RESEARCH_ESTIMATE_ALLOWED')
        self.assertFalse(r['physical_safety_certified'])
        self.assertAlmostEqual(r['estimated_ah'],1.8976961886115744,places=11)
        self.assertAlmostEqual(r['upper_ah']-r['estimated_ah'],r['measurement_budget_ah'],places=12)
        self.assertAlmostEqual(r['estimated_ah']-r['lower_ah'],r['measurement_budget_ah'],places=12)
if __name__=='__main__':unittest.main()
