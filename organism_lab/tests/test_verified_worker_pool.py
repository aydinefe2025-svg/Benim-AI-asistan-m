import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from organism_lab.verified_worker_pool import run_pool

class VerifiedWorkerPoolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.ledger=Path(self.temp.name)/'receipts.sqlite3'
    def job(self,n): return {'type':'csv_mean','values':[n,n+2,n+4]}
    def test_two_real_processes_and_correct_values(self):
        jobs=[self.job(i) for i in range(20)]
        result=run_pool(jobs,ledger_path=self.ledger,workers=2)
        self.assertEqual(result['submitted'],20)
        self.assertEqual(result['computed'],20)
        self.assertEqual(result['reused'],0)
        self.assertEqual(result['invalid'],0)
        self.assertEqual(len(result['worker_pids']),2)
        self.assertTrue(all(p != os.getpid() for p in result['worker_pids']))
        self.assertEqual([x['result'] for x in result['records']],[i+2 for i in range(20)])
        self.assertTrue(all(x['status']=='computed_unverified' for x in result['records']))
    def test_idempotence_on_second_call_and_database_uniqueness(self):
        jobs=[self.job(i) for i in range(5)]
        a=run_pool(jobs,ledger_path=self.ledger,workers=2)
        before=self.ledger.read_bytes()
        b=run_pool(jobs,ledger_path=self.ledger,workers=2)
        self.assertEqual((a['computed'],a['reused']),(5,0))
        self.assertEqual((b['computed'],b['reused']),(0,5))
        self.assertEqual(self.ledger.read_bytes(),before)
        with closing(sqlite3.connect(self.ledger)) as con:
            self.assertEqual(con.execute('SELECT count(*) FROM receipts').fetchone()[0],5)
    def test_invalid_jobs_do_not_break_good_jobs_or_persist(self):
        items=[self.job(1),{'type':'run_shell','command':'whoami'},{'type':'csv_mean','values':[2,True]}]
        out=run_pool(items,ledger_path=self.ledger,workers=2)
        self.assertEqual((out['computed'],out['invalid']),(1,2))
        self.assertEqual([x['status'] for x in out['records']], ['computed_unverified','rejected','rejected'])
    def test_tampered_receipt_fails_closed(self):
        run_pool([self.job(0)],ledger_path=self.ledger,workers=1)
        with closing(sqlite3.connect(self.ledger)) as con:
            con.execute("UPDATE receipts SET result_json='999' WHERE task_sha256=(SELECT task_sha256 FROM receipts LIMIT 1)")
            con.commit()
        with self.assertRaisesRegex(ValueError,'receipt integrity'):
            run_pool([self.job(0)],ledger_path=self.ledger,workers=1)
    def test_colliding_input_duplicate_in_batch(self):
        jobs=[self.job(2), self.job(2), self.job(5)]
        out=run_pool(jobs,ledger_path=self.ledger,workers=2)
        self.assertEqual((out['computed'],out['reused'],out['duplicate_in_batch']),(2,0,1))
        self.assertEqual(out['records'][1]['status'],'duplicate')
    def test_duplicate_invalid_inputs_stay_rejected(self):
        bad={'type':'run_shell','command':'whoami'}
        out=run_pool([bad,bad],ledger_path=self.ledger,workers=1)
        self.assertEqual(out['invalid'],2)
        self.assertEqual(out['duplicate_in_batch'],0)
        self.assertEqual([x['status'] for x in out['records']], ['rejected','rejected'])

    def test_code_version_changes_invalidate_cached_output(self):
        from unittest.mock import patch
        from organism_lab import verified_worker_pool as module
        job=self.job(0)
        first=run_pool([job],ledger_path=self.ledger,workers=1)
        altered='0'*64 if first['source_sha256']!='0'*64 else '1'*64
        with patch.object(module,'_engine_sha',return_value=altered):
            fresh=run_pool([job],ledger_path=self.ledger,workers=1)
        self.assertEqual((first['computed'],fresh['computed']), (1,1))
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM receipts').fetchone()[0],2)

    def test_unrelated_sqlite_file_not_modified(self):
        with closing(sqlite3.connect(self.ledger)) as db:
            db.execute('CREATE TABLE customers (x INTEGER)')
            db.execute('INSERT INTO customers VALUES (123)')
            db.commit()
        with self.assertRaisesRegex(ValueError,'unrelated SQLite'):
            run_pool([self.job(1)],ledger_path=self.ledger,workers=1)
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute('SELECT x FROM customers').fetchone(),(123,))
            self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE name='receipts'").fetchone()[0],0)

    def test_no_network_or_malicious_python(self):
        out=run_pool([{'type':'run_shell','command':'curl example.com'}],ledger_path=self.ledger,workers=1)
        self.assertEqual(out['invalid'],1)
    def test_worker_and_input_budgets(self):
        for k in [0,3,True]:
            with self.subTest(workers=k),self.assertRaises(ValueError):run_pool([self.job(1)],ledger_path=self.ledger,workers=k)
        with self.assertRaises(ValueError): run_pool([],ledger_path=self.ledger,workers=1)
        with self.assertRaises(ValueError): run_pool([self.job(1)]*33,ledger_path=self.ledger,workers=2)
    def test_restart_is_independent_process(self):
        # Different OS invocation; prevents mistaking a module variable for durability.
        script=("from organism_lab.verified_worker_pool import run_pool;"
                "import json;"
                "print(json.dumps(run_pool([{'type':'csv_mean','values':[1,3,5]}],"
                f"ledger_path={str(self.ledger)!r},workers=1)))")
        first=subprocess.run([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[2],capture_output=True,text=True,timeout=20,check=True)
        second=subprocess.run([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[2],capture_output=True,text=True,timeout=20,check=True)
        x,y=map(json.loads,[first.stdout,second.stdout])
        self.assertEqual((x['computed'],y['reused']),(1,1))
        self.assertEqual(x['records'][0]['result'],y['records'][0]['result'])

if __name__=='__main__':unittest.main()
