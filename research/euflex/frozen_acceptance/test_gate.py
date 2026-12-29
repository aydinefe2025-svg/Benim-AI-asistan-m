import unittest,json,copy
from pathlib import Path
from gate import assess
R=json.loads(Path(__file__).with_name('source_receipt.json').read_text())
class GateTests(unittest.TestCase):
    def test_real_receipt_is_not_release(self):
        x=assess(R)
        self.assertEqual(x['decision'],'HOLD')
        self.assertEqual(x['meter']['unresolved'],223)
        self.assertEqual(x['meter']['complete_outside_tolerance'],184)
        self.assertEqual(x['events_held'],10)
        self.assertFalse(x['payment_certified'])
        self.assertFalse(x['physical_savings_certified'])
        self.assertFalse(x['contract_entitlement_certified'])
    def test_tampered_totals_rejected(self):
        a=copy.deepcopy(R);a['totals']['within_0_001_end']=7339
        with self.assertRaises(ValueError): assess(a)
    def test_duplicate_event_rejected(self):
        a=copy.deepcopy(R);a['by_event'][1]['event']=a['by_event'][0]['event']
        with self.assertRaises(ValueError): assess(a)
    def test_wrong_source_rejected(self):
        a=copy.deepcopy(R);a['archive_sha256']='0'*64
        with self.assertRaises(ValueError): assess(a)
    def test_failed_ci_rejected(self):
        a=copy.deepcopy(R);a['conclusion']='failure'
        with self.assertRaises(ValueError): assess(a)
    def test_negative_count_rejected(self):
        a=copy.deepcopy(R);a['by_event'][0]['missing']=-1
        with self.assertRaises(ValueError): assess(a)
    def test_false_payment_claim_is_rejected(self):
        a=copy.deepcopy(R);a['payment_certified']=True
        with self.assertRaises(ValueError): assess(a)
    def test_boolean_count_rejected(self):
        a=copy.deepcopy(R);a['by_event'][3]['incomplete']=True
        with self.assertRaises(ValueError): assess(a)
    def test_unsupported_exact_count_rejected(self):
        a=copy.deepcopy(R);a['by_event'][0]['exact_end']=136
        with self.assertRaises(ValueError): assess(a)
    def test_inconsistent_partition_rejected(self):
        a=copy.deepcopy(R);a['by_event'][0]['complete']-=1
        with self.assertRaises(ValueError): assess(a)
if __name__=='__main__':unittest.main()
