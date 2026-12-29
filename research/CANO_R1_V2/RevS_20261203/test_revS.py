import pathlib,unittest,sys,tempfile,hashlib,json
import numpy as np
from revS_orientation_gate import evaluate,write,OEM_DIMENSIONS_MM
from revH_screen import EXPECTED_SHA
ROOT=pathlib.Path(__file__).resolve().parent
SOURCE=ROOT/'source'/'R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class RevSChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=evaluate(SOURCE)
        cls.error_tol=evaluate(SOURCE,uncertainty_mm=2)
    def test_source_hash(self):self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),EXPECTED_SHA)
    def test_all_six_orientations(self):self.assertEqual(len(self.result['orientation_cases']),6)
    def test_result_denies_physical_release(self):self.assertEqual(self.result['physical_release'],'NO_GO')
    def test_reject_unknown_orientation(self):self.assertFalse(self.result['all_six_axis_aligned_cases_model_certified'])
    def test_candidate_fail_closed(self):self.assertEqual(self.result['current_candidate_design_gate'],'REJECT_AS_ORIENTATION_UNCERTAIN')
    def test_nominal_permutation_included(self):
        self.assertIn([20.0,26.0,34.0],[r['orientation_box_xyz_mm'] for r in self.result['orientation_cases']])
    def test_unmeasured_shaft(self):self.assertFalse(self.result['manufacturer_horn_and_mounting_holes_verified'])
    def test_unknown_real_rotation(self):self.assertTrue(self.result['arbitrary_rotation_not_checked'])
    def test_uncertainty_rejected(self):self.assertFalse(self.error_tol['all_six_axis_aligned_cases_model_certified'])
    def test_center_rejected_nonfinite(self):
        with self.assertRaises(ValueError):evaluate(SOURCE,center_mm=(0,float('nan'),30))
    def test_orientation_fake_dimensions_rejected(self):
        with self.assertRaises(ValueError):evaluate(SOURCE,dimensions_mm=(19,34,26))
    def test_bool_uncertainty_rejected(self):
        with self.assertRaises(ValueError):evaluate(SOURCE,uncertainty_mm=True)
    def test_bad_gap_rejected(self):
        with self.assertRaises(ValueError):evaluate(SOURCE,gap_mm=-2)
    def test_bad_floor_rejected(self):
        with self.assertRaises(ValueError):evaluate(SOURCE,ground_min_mm=float('inf'))
    def test_missing_source_rejected(self):
        with self.assertRaises(ValueError):evaluate('/tmp/invalid_cano_source_123456.glb')
    def test_source_mutation_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'bad.glb'; p.write_bytes(SOURCE.read_bytes()[:-12]+b'AAAAAAAAAAAA')
            with self.assertRaises(ValueError):evaluate(p)
    def test_two_mm_dilated_dims(self):
        for c in self.error_tol['orientation_cases']:
            self.assertEqual(c['expanded_box_xyz_mm'],[x+4 for x in c['orientation_box_xyz_mm']])
    def test_any_unknown_case_no_as_pass(self):
        self.assertTrue(any(not r['all_required_model_gates_pass'] for r in self.result['orientation_cases']))
    def test_no_drive_part_modeled(self):self.assertFalse(self.result['transfer_mechanism_modeled'])
    def test_no_energization(self):self.assertFalse(self.result['hardware_energization_authorized'])
if __name__=='__main__':unittest.main()