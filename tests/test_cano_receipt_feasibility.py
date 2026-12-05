import tempfile, unittest
from pathlib import Path
from core.agent_colony import AgentColony
from core.agent_evolution import CandidateResult
from core.colony_restore import restore_empty_colony

class ReceiptFeasibilityTests(unittest.TestCase):
    def test_impossible_transitions_are_rejected_before_record(self):
        with tempfile.TemporaryDirectory() as d:
            c=AgentColony(Path(d)/"test.db")
            a=c.create_founder("research","Synthetic")
            b=CandidateResult("base",0,3,("fixture",),True,False,"a"*64)
            m={"comparison":"accepted_feedback_retrieval_only","model_weights_updated":False,
               "benchmark_sha256":"a"*64,"baseline":b,"candidate":b,
               "reproducible":{"baseline":True,"candidate":True},
               "improved_case_ids":["a"],"regressed_case_ids":["b"]}
            with self.assertRaises(ValueError):
                c.record_benchmark(a,"fixture",m)
            self.assertEqual(c.list_benchmarks(a),[])
    def test_impossible_restored_receipt_is_rejected(self):
        for base,candidate,improved,regressed in [(0,0,1,1),(3,0,-1,2)]:
            with self.subTest(counts=(base,candidate,improved,regressed)), tempfile.TemporaryDirectory() as d:
                c=AgentColony(Path(d)/"test.db")
                data={"agents":[{"id":"a","parent_id":None,"generation":0,"role":"research","instructions":"Synthetic","state":"active","created_at":"2026-01-01"}],"feedback":[],"reviews":[],
                      "benchmarks":[{"id":"b","agent_id":"a","dataset_ref":"fixture","benchmark_sha256":"a"*64,"baseline_passed":base,"candidate_passed":candidate,"total_cases":3,"baseline_reproducible":1,"candidate_reproducible":1,"improved_cases":improved,"regressed_cases":regressed,"created_at":"2026-01-01"}]}
                with self.assertRaises(ValueError):
                    restore_empty_colony(c,data)
                with c._db() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0],0)
if __name__=="__main__": unittest.main()
