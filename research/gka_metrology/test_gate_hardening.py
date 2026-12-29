import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from diagnostic_gate import gate
from test_diagnostic_gate import VALID,A
class Hardening(unittest.TestCase):
    def rejected(self,md,a):
        r=gate(md,a)
        self.assertEqual(r['status'],'REJECT')
        self.assertNotIn('estimated_ah',r)
        self.assertFalse(r['physical_safety_certified'])
    def test_malformed_metadata(self):
        for x in [None,[],42,'text']:
            self.rejected(x,A)
    def test_malformed_anchors(self):
        for x in [None,42,{},'4.2', [4.2,10**1000,4.1]]:
            self.rejected(VALID,x)
    def test_boolean_current(self):
        self.rejected(VALID|{'current_a':True},A)
    def test_overflowing_uncertainty(self):
        self.rejected(VALID|{'reference_bound_ah':10**1000},A)
    def test_implausible_estimate(self):
        self.rejected(VALID,[4.0,3.2,4.3])
    def test_invalid_model_file(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'frozen.json'
            with patch('diagnostic_gate.MODEL_PATH',p):
                self.rejected(VALID,A)
                p.write_text('{}')
                self.rejected(VALID,A)
    def test_nominal_preserved(self):
        r=gate(VALID,A)
        self.assertEqual(r['status'],'RESEARCH_ESTIMATE_ALLOWED')
        self.assertAlmostEqual(r['estimated_ah'],1.8976961886115744,places=11)
if __name__=='__main__':unittest.main()
