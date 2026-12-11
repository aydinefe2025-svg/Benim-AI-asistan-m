"""Separate positive learning gain from a saturated non-regression check."""
import json
import tempfile
import unittest
from pathlib import Path

from core.agent_colony import AgentColony
from core.cano_autonomous_improvement import run_bounded_improvement_cycle

LESSON = "Always verify evidence against the exact requested target."


def suite(prefix):
    return json.dumps([{"case_id":str(i),"prompt":f"{prefix} question {i}: verify evidence against target","expected":"correct"} for i in range(5)])


class Client:
    def __init__(self, primary, held):
        self.primary, self.held = primary, held
        self.calls = 0
    def chat(self, model, system, prompt):
        self.calls += 1
        if "CANO improvement candidate." in system:
            return LESSON
        if "Primary question" in prompt:
            before, after = self.primary
        elif "Holdout question" in prompt:
            before, after = self.held
        else:
            return "Verify evidence against the exact target."
        return after if LESSON in prompt else before


class CeilingTests(unittest.TestCase):
    def run_cycle(self, primary, held):
        with tempfile.TemporaryDirectory() as d:
            colony=AgentColony(Path(d)/"colony.sqlite")
            author=colony.create_founder("research","Verify evidence")
            reviewer=colony.spawn(author,"reviewer","Review evidence",approved=True)
            client=Client(primary, held)
            result=run_bounded_improvement_cycle(colony,author,reviewer,
                "Verify evidence against the exact target",suite("Primary"),"p-v1",
                holdout_cases_json=suite("Holdout"),holdout_dataset_ref="h-v1",
                client=client,model="fixture")
            with colony._db() as db:
                accepted=db.execute("SELECT count(*) FROM colony_feedback WHERE accepted=1").fetchone()[0]
            self.assertEqual(accepted,0)
            self.assertLessEqual(client.calls,44)
            return result

    def test_gain_and_perfect_holdout_is_distinct_from_two_gains(self):
        result=self.run_cycle(("wrong","correct"),("correct","correct"))
        self.assertEqual(result["status"],"review_pending")
        self.assertEqual(result["learning_gate"],"gain_with_saturated_control_v2")
        self.assertEqual(result["benchmark"]["delta"],1.0)
        self.assertEqual(result["holdout_benchmark"]["delta"],0.0)

    def test_saturated_primary_and_holdout_gain(self):
        result=self.run_cycle(("correct","correct"),("wrong","correct"))
        self.assertEqual(result["status"],"review_pending")
        self.assertEqual(result["learning_gate"],"gain_with_saturated_control_v2")

    def test_two_perfect_suites_are_not_learning(self):
        result=self.run_cycle(("correct","correct"),("correct","correct"))
        self.assertEqual(result["status"],"not_improved")
        self.assertIsNone(result["feedback_id"])
        self.assertEqual(result["learning_gate"],"no_gain")

    def test_nonperfect_tie_or_regression_is_rejected(self):
        for held in (("wrong","wrong"),("correct","wrong")):
            with self.subTest(held=held):
                result=self.run_cycle(("wrong","correct"),held)
                self.assertEqual(result["status"],"not_improved")
                self.assertIsNone(result["feedback_id"])
