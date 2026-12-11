import json
from pathlib import Path
import sqlite3
from contextlib import closing
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]

class BatchTest(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.d=Path(t.name)
        self.manifest=self.d/"plan.json"
        (self.d/"a.csv").write_bytes(b"value,unit\n2,mm\n4,mm\n")
        (self.d/"other.csv").write_bytes(b"value,unit\n9,mm\n")
        (self.d/"left.csv").write_bytes(b"id,value,unit\nA,1,mm\n")
        (self.d/"right.csv").write_bytes(b"id,value,unit\nA,2,mm\n")
        self.jobs=[
            {"id":"summary","op":"summary","input":"a.csv"},
            {"id":"paired","op":"compare","left":"left.csv","right":"right.csv","tolerance":"0.1","after":["summary"]},
            {"id":"dependent","op":"summary","input":"a.csv","after":["paired"]},
            {"id":"independent","op":"summary","input":"other.csv"}]
        self.save()
    def save(self):
        self.manifest.write_text(json.dumps({"schema":"cano.measurement_batch.v1","jobs":self.jobs}),encoding="utf8")
    def cli(self,*args):
        return subprocess.run([sys.executable,"-m","scripts.cano_measurement_batch",str(self.d),"plan.json",*args],
                              cwd=ROOT,capture_output=True,encoding="utf8",timeout=10)
    def statuses(self,r): return {j["id"]:j["status"] for j in r["jobs"]}

    def test_resume_and_independent_job_survives_comparison_failure(self):
        first=self.cli("--max-jobs","1")
        self.assertEqual(first.returncode,4,first.stderr)
        self.assertEqual(json.loads(first.stdout)["executed"],1)
        second=self.cli()
        self.assertEqual(second.returncode,3,second.stderr)
        receipt=json.loads(second.stdout)
        self.assertEqual(self.statuses(receipt),{"summary":"ok","paired":"different",
                            "dependent":"blocked","independent":"ok"})
        self.assertEqual((receipt["executed"],receipt["reused"],receipt["provider_calls"]),(2,1,0))
        self.assertEqual(json.loads(self.cli().stdout)["reused"],3)

    def test_changed_input_rechecks_dependency_but_not_other_jobs(self):
        self.assertEqual(self.cli().returncode,3)
        (self.d/"right.csv").write_bytes(b"id,value,unit\nA,1,mm\n")
        reply=self.cli()
        self.assertEqual(reply.returncode,0,reply.stderr)
        r=json.loads(reply.stdout)
        self.assertEqual((r["executed"],r["reused"]),(2,2))
        self.assertTrue(all(j["status"]=="ok" for j in r["jobs"]))

    def test_path_traversal_forward_dependencies_and_unknown_op(self):
        for job in ({"id":"summary","op":"summary","input":"../secret.csv"},
                    {"id":"summary","op":"summary","input":"a.csv","after":["independent"]},
                    {"id":"summary","op":"shell","input":"a.csv"}):
            self.jobs[0]=job;self.save()
            r=self.cli()
            self.assertEqual(r.returncode,2)
            self.assertFalse(r.stdout)
            self.assertFalse((self.d/".cano-measurement-batch.sqlite3").exists())

    def test_corrupted_cache_is_recomputed(self):
        self.assertEqual(self.cli().returncode,3)
        with closing(sqlite3.connect(self.d/".cano-measurement-batch.sqlite3")) as db, db:
            db.execute("UPDATE cached_jobs SET result='{}'")
        v=json.loads(self.cli().stdout)
        self.assertEqual((v["executed"],v["reused"]),(3,0))

    def test_blob_cache_corruption_is_recomputed_without_crashing(self):
        self.assertEqual(self.cli().returncode,3)
        state=self.d/".cano-measurement-batch.sqlite3"
        with closing(sqlite3.connect(state)) as db, db:
            db.execute("UPDATE cached_jobs SET result=?", (sqlite3.Binary(b"{}"),))
        repaired=self.cli()
        self.assertEqual(repaired.returncode,3,repaired.stderr)
        result=json.loads(repaired.stdout)
        self.assertEqual((result["executed"],result["reused"]),(3,0))
        self.assertEqual(self.statuses(result),{"summary":"ok","paired":"different",
                         "dependent":"blocked","independent":"ok"})
        repeat=self.cli()
        self.assertEqual(repeat.returncode,3,repeat.stderr)
        self.assertEqual(json.loads(repeat.stdout)["reused"],3)

    def test_invalid_data_stops_dependents_not_independent_job(self):
        (self.d/"a.csv").write_bytes(b"value,unit\nNaN,mm\n")
        r=self.cli()
        self.assertEqual(r.returncode,3)
        self.assertEqual(self.statuses(json.loads(r.stdout)),{"summary":"invalid","paired":"blocked",
                        "dependent":"blocked","independent":"ok"})


    def test_incorrect_comparison_is_rejected_by_independent_verification(self):
        from unittest.mock import patch
        from scripts.cano_measurement_batch import run_batch
        false={"status":"match","outside":0}
        with patch("scripts.cano_measurement_batch.compare_measurements",return_value=false):
            r=run_batch(self.d,"plan.json")
        self.assertEqual(self.statuses(r),{"summary":"ok","paired":"verification_failed",
                                        "dependent":"blocked","independent":"ok"})

    def test_engine_upgrade_rechecks_only_steps_using_changed_implementation(self):
        import shutil
        tool_root=self.d/"toolchain"
        files=["scripts/cano_measurement_batch.py","core/cano_measurement_csv.py","core/cano_measurement_compare.py"]
        for rel in files:
            out=tool_root/rel
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/rel,out)
        self.jobs=[self.jobs[0],dict(self.jobs[1],after=[])]
        (self.d/"right.csv").write_bytes((self.d/"left.csv").read_bytes())
        self.save()
        def isolated():
            out=subprocess.run([sys.executable,"-S","-m","scripts.cano_measurement_batch",str(self.d),"plan.json"],
                               cwd=tool_root,capture_output=True,encoding="utf8",timeout=10)
            self.assertEqual(out.returncode,0,out.stderr)
            return json.loads(out.stdout)
        first=isolated()
        self.assertEqual((first["executed"],first["reused"]),(2,0))
        quiet=isolated()
        self.assertEqual((quiet["executed"],quiet["reused"]),(0,2))
        before=quiet.get("engine_fingerprints")
        engine=tool_root/"core/cano_measurement_csv.py"
        engine.write_bytes(engine.read_bytes()+b"\n# fixture engine revision\n")
        later=isolated()
        self.assertEqual((later["executed"],later["reused"]),(1,1))
        self.assertEqual(before["compare"],later["engine_fingerprints"]["compare"])
        self.assertNotEqual(before["summary"],later["engine_fingerprints"]["summary"])
        engine.write_bytes(engine.read_bytes().replace(b"\r\n",b"\n").replace(b"\n",b"\r\n"))
        self.assertEqual((isolated()["executed"],isolated()["reused"]),(0,2))

    def test_cache_with_valid_checksum_but_wrong_result_is_repaired(self):
        import hashlib
        from contextlib import closing
        self.assertEqual(self.cli().returncode,3)
        state=self.d/".cano-measurement-batch.sqlite3"
        altered=0
        with closing(sqlite3.connect(state)) as db, db:
            for fingerprint,raw in db.execute("SELECT fingerprint,result FROM cached_jobs").fetchall():
                item=json.loads(raw)
                report=item["report"]
                if report.get("schema")=="cano.measurement.v1" and report["count"]==2:
                    report["mean"]="999"
                elif report.get("schema")=="cano.measurement_compare.v1":
                    item["status"]="ok"
                    report["status"]="match"
                else:
                    continue
                modified=json.dumps(item,sort_keys=True,separators=(",",":"))
                db.execute("UPDATE cached_jobs SET result=?,sha=? WHERE fingerprint=?",
                           (modified,hashlib.sha256(modified.encode()).hexdigest(),fingerprint))
                altered+=1
        self.assertEqual(altered,2)
        # Limited execution budget: repaired summary must not let the fake comparison
        # pass its dependent before the comparison itself is independently repaired.
        limited=json.loads(self.cli("--max-jobs","1").stdout)
        self.assertEqual(self.statuses(limited),{"summary":"ok","paired":"pending",
                         "dependent":"pending","independent":"ok"})
        self.assertEqual((limited["executed"],limited["reused"]),(1,1))
        self.assertEqual(limited["jobs"][0]["report"]["mean"],"3")
        repaired=self.cli()
        self.assertEqual(repaired.returncode,3,repaired.stderr)
        receipt=json.loads(repaired.stdout)
        self.assertEqual(self.statuses(receipt),{"summary":"ok","paired":"different",
                         "dependent":"blocked","independent":"ok"})
        self.assertEqual((receipt["executed"],receipt["reused"]),(1,2))
        self.assertEqual(json.loads(self.cli().stdout)["reused"],3)
