import json
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]

class MeasurementCliTest(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.d=Path(t.name)
        self.left=self.d/"left.csv"
        self.right=self.d/"right.csv"
        self.raw=self.d/"measurements.csv"
        self.left.write_bytes(b"id,value,unit\nA,1.1,mm\nB,2,mm\n")
        self.right.write_bytes(b"id,value,unit\nB,2,mm\nA,1.2,mm\n")
        self.raw.write_bytes(b"value,unit\n0.1,mm\n0.2,mm\n")

    def cli(self,*args):
        return subprocess.run([sys.executable,"-m","scripts.cano_measurements",*map(str,args)],
                              cwd=ROOT,capture_output=True,encoding="utf8",timeout=10)

    def test_summary_returns_one_json_document_and_zero(self):
        r=self.cli("summary",self.raw)
        self.assertEqual(r.returncode,0,r.stderr)
        body=json.loads(r.stdout)
        self.assertEqual((body["sum"],body["mean"],body["provider_calls"]),("0.3","0.15",0))
        self.assertEqual(body["input_sha256"],hashlib.sha256(self.raw.read_bytes()).hexdigest())

    def test_compare_distinguishes_pass_difference_and_invalid_data(self):
        for tol,expected,status in [("0.1",0,"match"),("0.09",3,"different")]:
            r=self.cli("compare",self.left,self.right,"--tolerance",tol)
            self.assertEqual(r.returncode,expected,r.stderr)
            self.assertEqual(json.loads(r.stdout)["status"],status)
        bogus=self.d/"bad.csv";bogus.write_bytes(b"id,value,unit\nA,=BAD,mm\n")
        r=self.cli("compare",self.left,bogus,"--tolerance","0.1")
        self.assertEqual(r.returncode,2)
        self.assertFalse(r.stdout)

    def test_saved_receipt_reproduced_and_altered_inputs_rejected(self):
        saved=self.d/"result.json"
        first=self.cli("compare",self.left,self.right,"--tolerance","0.09")
        self.assertEqual(first.returncode,3)
        saved.write_text(first.stdout,encoding="utf8")
        replay=self.cli("verify",self.left,self.right,saved,"--tolerance","0.09")
        self.assertEqual(replay.returncode,3,replay.stderr)
        self.assertEqual(json.loads(replay.stdout)["status"],"reproduced")
        self.right.write_bytes(b"id,value,unit\nA,1.1,mm\nB,2,mm\n")
        rejected=self.cli("verify",self.left,self.right,saved,"--tolerance","0.09")
        self.assertEqual(rejected.returncode,2)
        self.assertFalse(rejected.stdout)

    def test_missing_path_does_not_emit_false_receipt(self):
        r=self.cli("summary",self.d/"missing.csv")
        self.assertEqual(r.returncode,2)
        self.assertFalse(r.stdout)
