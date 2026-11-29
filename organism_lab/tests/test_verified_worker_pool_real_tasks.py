"""Actual fixed-schema task cases, executed in separate OS worker processes.

This test is skipped in the isolated red/green fixture (no full repo engines),
and executes in the actual GitHub repository CI with the real task dispatcher.
"""
from contextlib import closing
import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

from organism_lab.verified_worker_pool import run_pool

REAL_TASK_ENGINE = importlib.util.find_spec("organism_lab.bounded_task_execution") is not None


@unittest.skipUnless(REAL_TASK_ENGINE, "standalone fixture has no real task executor")
class RealFunctionWorkerTests(unittest.TestCase):
    def test_24_separate_predeclared_tasks_with_12_oracle_checks_per_worker_pool(self):
        jobs = []
        expected = []
        for k in range(4):
            jobs.extend([
                {"type": "csv_mean", "values": [k+1, k+3, k+5]},
                {"type": "json_nested_lookup", "data": {"batch": {str(k): 11+k}},
                 "path": ["batch", str(k)]},
                {"type": "unit_conversion", "amount": 0.125*(k+1),
                 "from": "kg", "to": "g"},
                {"type": "linear_fit_slope", "points": [[x, (k-2)*x + 7]
                                                              for x in (-1,0,1,2)]},
                {"type": "python_bug_fix",
                 "source": "def add(a,b):\n    return a-b\n",
                 "test": f"add({k+2},{k+4})=={2*k+6}"},
                {"type": "source_citation_check",
                 "claim": f"Sample size {k+21}",
                 "sources": [{"id": f"s-{k}", "text": f"Sample size {k+21} appears here.",
                              "peer_reviewed": bool(k%2)}],
                 "must_peer_review": True},
            ])
            expected.extend([k+3,11+k,125.0*(k+1),float(k-2),"return a+b",bool(k%2)])
        self.assertEqual(len(jobs),24)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"real_workers.sqlite3"
            first=run_pool(jobs,ledger_path=path,workers=2)
            self.assertEqual((first["computed"],first["reused"],first["invalid"]),(24,0,0))
            self.assertEqual(len(first["worker_pids"]),2)
            self.assertEqual([r["result"] for r in first["records"]],expected)
            self.assertTrue(all(r["status"]=="computed_unverified" for r in first["records"]))
            again=run_pool(jobs,ledger_path=path,workers=2)
            self.assertEqual((again["computed"],again["reused"]),(0,24))
            self.assertEqual([r["result"] for r in again["records"]],expected)
            with closing(sqlite3.connect(path)) as con:
                self.assertEqual(con.execute("SELECT count(*) FROM receipts").fetchone()[0],24)

if __name__ == "__main__":
    unittest.main()
