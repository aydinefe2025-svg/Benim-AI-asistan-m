import json
import tempfile
import unittest
from pathlib import Path

from core.agent_colony import AgentColony
from core.benchmark_harness import BenchmarkCase, run_colony_memory_benchmark
from core.cano_autonomous_improvement import evaluate_lesson_candidate, run_bounded_improvement_cycle

CALC = "Yirmi üç kaydın sekizi eksik. Mevcut kayıt sayısını yalnız sayı olarak yaz."
LESSON = "Keep answers evidence-based and clearly state uncertainty."

class Client:
    def __init__(self):
        self.calls = 0
    def chat(self, model, system, prompt):
        self.calls += 1
        return LESSON

class MemoryCalculationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.colony = AgentColony(Path(self.tmp.name) / "fixture.sqlite")
        self.author = self.colony.create_founder("research", "Check evidence")
        self.reviewer = self.colony.spawn(self.author, "review", "Check claims", approved=True)
        self.client = Client()
        self.cases = tuple(BenchmarkCase(str(i), "Evidence question " + str(i), "answer") for i in range(4)) + (BenchmarkCase("calc", CALC, "15"),)

    def test_accepted_memory_benchmark_rejects_bypass_before_calls(self):
        with self.assertRaisesRegex(ValueError, "deterministic"):
            run_colony_memory_benchmark(self.colony, self.author, self.cases, client=self.client, model="fixture", source_refs=("test-v1",))
        self.assertEqual(self.client.calls, 0)

    def test_candidate_benchmark_rejects_bypass_before_calls(self):
        with self.assertRaisesRegex(ValueError, "deterministic"):
            evaluate_lesson_candidate(self.colony, self.author, LESSON, self.cases, client=self.client, model="fixture", dataset_ref="test-v1")
        self.assertEqual(self.client.calls, 0)

    def test_holdout_rejected_before_review_or_feedback_mutation(self):
        primary = [{"case_id": str(i), "prompt": "Primary question " + str(i), "expected": "answer"} for i in range(5)]
        holdout = [vars(case) for case in self.cases]
        with self.assertRaisesRegex(ValueError, "deterministic"):
            run_bounded_improvement_cycle(self.colony, self.author, self.reviewer, "Review evidence", json.dumps(primary), "primary-v1", client=self.client, model="fixture", holdout_cases_json=json.dumps(holdout), holdout_dataset_ref="holdout-v1")
        self.assertEqual(self.client.calls, 0)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM colony_feedback").fetchone()[0], 0)
