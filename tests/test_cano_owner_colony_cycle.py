"""Integration contract for one authorized, durable owner cycle."""
import json
import tempfile
import unittest
from pathlib import Path
from core.agent_colony import AgentColony
from core import cano_autonomous_improvement as improvement


LESSON = "Always check evidence before asserting an experimental result."


def suite(prefix):
    return json.dumps([{"case_id":str(i),"prompt":f"{prefix} question {i}: experimental evidence","expected":"correct"} for i in range(5)])


class FixtureClient:
    def __init__(self):
        self.calls = 0
    def chat(self, model, system, prompt):
        self.calls += 1
        if "CANO improvement candidate." in system:
            return LESSON
        if "question" in prompt and "experimental evidence" in prompt:
            return "correct" if LESSON in prompt else "wrong"
        return "Check evidence and identify unverified results."


class OwnerCycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.colony = AgentColony(Path(tmp.name) / "owner.sqlite")
        self.colony.create_founder("research", "Check evidence")
        self.client = FixtureClient()
        self.checkpoints = 0

    def checkpoint(self):
        self.checkpoints += 1

    def cycle(self, **kwargs):
        fn = getattr(improvement, "run_owner_colony_cycle", None)
        self.assertTrue(callable(fn), "Missing integrated owner cycle")
        return fn(self.colony, "Review evidence", suite("Training"), "train-v1",
                   holdout_cases_json=suite("Holdout"), holdout_dataset_ref="hold-v1",
                   client=self.client, model="fixture", checkpoint=self.checkpoint,
                   **kwargs)

    def test_one_authorization_grows_and_runs_and_measures_without_activating(self):
        result = self.cycle(approved=True)
        self.assertEqual(len(result["created"]), 3)
        self.assertEqual(result["mission"]["status"], "review_pending")
        self.assertEqual(len(result["mission"]["stages"]), 4)
        executing = {stage["agent_id"] for stage in result["mission"]["stages"]}
        self.assertEqual(len(executing), 4)
        self.assertTrue(set(result["created"]) <= executing)
        self.assertEqual(result["improvement"]["status"], "review_pending")
        self.assertLessEqual(self.client.calls, 48)
        self.assertGreaterEqual(self.checkpoints, 7)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT count(*) FROM colony_feedback WHERE accepted=1").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM colony_feedback WHERE accepted=0").fetchone()[0], 1)

    def test_no_authorization_no_growth_or_provider_calls(self):
        with self.assertRaises(PermissionError):
            self.cycle(approved=False)
        self.assertEqual(self.client.calls, 0)
        self.assertEqual(self.checkpoints, 0)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0], 1)

    def test_failed_initial_checkpoint_stops_growth_and_provider_calls(self):
        def fail():
            raise RuntimeError("stale baseline")
        self.checkpoint = fail
        with self.assertRaises(RuntimeError):
            self.cycle(approved=True)
        self.assertEqual(self.client.calls, 0)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0], 1)


    def test_insufficient_capacity_blocks_before_any_provider_calls(self):
        # A four-stage mission with founder fallback is not four specialists.
        # Fail before growth or provider calls rather than claiming success.
        self.colony.max_agents = 3
        with self.assertRaisesRegex(RuntimeError, "four distinct active"):
            self.cycle(approved=True)
        self.assertEqual(self.client.calls, 0)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM colony_feedback").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
