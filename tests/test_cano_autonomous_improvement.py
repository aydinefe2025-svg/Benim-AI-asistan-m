import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from core.agent_colony import AgentColony
from core.cano_autonomous_improvement import (
    evaluate_lesson_candidate,
    run_bounded_improvement_cycle,
)
from core.benchmark_harness import BenchmarkCase
from core.openrouter_free_client import OpenRouterError


LESSON = "Keep answers evidence-based and clearly state uncertainty."


class FakeClient:
    def __init__(self, *, candidate_helps=True):
        self.calls = 0
        self.candidate_helps = candidate_helps

    def chat(self, model, system, prompt):
        self.calls += 1
        if "CANO improvement candidate." in system:
            return LESSON
        if "Critically review" in prompt:
            return "The draft should separate evidence and uncertainty."
        if "Revise your draft" in prompt:
            return "Revision separates evidence and uncertainty."
        if LESSON in prompt and self.candidate_helps:
            return "improved"
        return "baseline"


class BoundedImprovementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.colony = AgentColony(Path(self.temp.name) / "colony.sqlite3")
        self.author = self.colony.create_founder(
            "research", "Separate facts from assumptions.")
        self.colony.grow_specialists(approved=True, batch_size=1)
        self.reviewer = self.colony.get(self.author)["id"]
        with self.colony._db() as db:
            self.reviewer = db.execute(
                "SELECT id FROM colony_agents WHERE id != ? LIMIT 1",
                (self.author,),
            ).fetchone()[0]

    def tearDown(self):
        self.temp.cleanup()

    def cases_json(self):
        import json
        return json.dumps([
            {"case_id": f"case-{i}", "prompt": f"Research evidence Prompt {i}", "expected": "improved"}
            for i in range(5)
        ])

    def test_cycle_generates_tests_and_saves_only_pending_proposal(self):
        client = FakeClient()
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer,
            "Review a short research summary.", self.cases_json(), "safe-v1",
            client=client, model="mock",
            holdout_cases_json=self.cases_json().replace("Prompt ", "New held-out question "),
            holdout_dataset_ref="safe-v2",
        )
        self.assertEqual(result["status"], "review_pending")
        self.assertEqual(result["provider_calls_max"], 44)
        self.assertEqual(client.calls, 44)
        self.assertFalse(result["candidate_activated"])
        self.assertFalse(result["model_weights_updated"])
        self.assertEqual(result["benchmark"]["candidate_passed"], 5)
        self.assertEqual(result["benchmark"]["baseline_passed"], 0)
        self.assertEqual(self.colony.lessons(self.author), [])
        with self.colony._db() as db:
            row = db.execute(
                "SELECT task,accepted FROM colony_feedback WHERE id=?",
                (result["feedback_id"],),
            ).fetchone()
        self.assertEqual(row["task"], "Review a short research summary.")
        self.assertEqual(row["accepted"], 0)
        with self.assertRaises(PermissionError):
            self.colony.approve_feedback(result["feedback_id"])
        approval = self.colony.approve_feedback(
            result["feedback_id"], approved=True)
        self.assertEqual(approval["status"], "accepted")
        self.assertEqual(self.colony.lessons(self.author)[0]["lesson"], LESSON)
        self.assertEqual(
            self.colony.lessons(
                self.author, task="Review a short research summary.")[0]["lesson"],
            LESSON,
        )

    def test_review_failure_is_safe_and_stage_categorized(self):
        error = OpenRouterError("secret provider message", status_code=429)
        with patch("core.cano_autonomous_improvement.AgentReviewLoop.execute", side_effect=error):
            result = run_bounded_improvement_cycle(
                self.colony, self.author, self.reviewer,
                "Review a short research summary.", self.cases_json(), "safe-v1",
                client=FakeClient(), model="mock",
            )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["failure_stage"], "review")
        self.assertEqual(result["failure_category"], "rate_limit")
        self.assertEqual(result["failure_type"], "OpenRouterError")
        self.assertIsNone(result["review_id"])
        self.assertEqual(self.colony.lessons(self.author), [])

    def test_no_measured_gain_never_creates_a_pending_lesson(self):
        client = FakeClient(candidate_helps=False)
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer,
            "Review a short research summary.", self.cases_json(), "safe-v1",
            client=client, model="mock",
        )
        self.assertEqual(result["status"], "not_improved")
        self.assertIsNone(result["feedback_id"])
        self.assertEqual(self.colony.lessons(self.author), [])
        self.assertEqual(client.calls, 24)

    def test_candidate_evaluation_requires_five_cases_and_blocks_secret_like_text(self):
        client = FakeClient()
        with self.assertRaises(ValueError):
            evaluate_lesson_candidate(
                self.colony, self.author, LESSON,
                (BenchmarkCase("only-one", "prompt", "expected"),),
                client=client, model="mock", dataset_ref="suite",
            )
        secret_cases = tuple(
            BenchmarkCase(f"case-{i}", f"prompt {i}", "expected")
            for i in range(4)
        ) + (BenchmarkCase("case-4", "token AIza" + "a" * 24, "expected"),)
        with self.assertRaises(ValueError):
            evaluate_lesson_candidate(
                self.colony, self.author, LESSON, secret_cases,
                client=client, model="mock", dataset_ref="suite",
            )
        self.assertEqual(client.calls, 0)

    def test_unapproved_candidate_lesson_is_only_temporary_test_context(self):
        client = FakeClient()
        result = evaluate_lesson_candidate(
            self.colony, self.author, LESSON,
            tuple(BenchmarkCase(f"case-{i}", f"Prompt {i}", "improved")
                  for i in range(5)),
            client=client, model="mock", dataset_ref="safe-v1",
        )
        self.assertTrue(result["eligible"])
        self.assertEqual(self.colony.lessons(self.author), [])


    def test_unicode_holdout_alias_is_rejected_before_review_or_model_calls(self):
        for alias in ("Ｐrompt 0", "Pro\u200bmpt 0"):
            with self.subTest(alias=alias):
                import json
                held = [{"case_id": f"held-{i}", "prompt": f"New held-out question {i}",
                         "expected": "improved"} for i in range(5)]
                held[0]["prompt"] = "Research evidence " + alias
                client = FakeClient()
                with self.assertRaisesRegex(ValueError, "Holdout prompts overlap"):
                    run_bounded_improvement_cycle(
                        self.colony, self.author, self.reviewer,
                        "Review a short research summary.", self.cases_json(), "safe-v1",
                        client=client, model="mock", holdout_cases_json=json.dumps(held),
                        holdout_dataset_ref="safe-v2")
                self.assertEqual(client.calls, 0)
                self.assertEqual(self.colony.lessons(self.author), [])


    def test_sensitive_evidence_labels_never_reach_provider_or_pending_memory(self):
        import json
        token = "gsk_" + "a" * 24
        for field in ("dataset", "holdout", "case_id", "model"):
            with self.subTest(field=field):
                primary = json.loads(self.cases_json())
                held = json.loads(self.cases_json().replace("Prompt ", "Held question "))
                primary_ref, held_ref, model = "safe-v1", "safe-v2", "mock"
                if field == "dataset":
                    primary_ref = token
                elif field == "holdout":
                    held_ref = token
                elif field == "case_id":
                    primary[0]["case_id"] = token
                else:
                    model = token
                client = FakeClient()
                with self.assertRaises(ValueError):
                    run_bounded_improvement_cycle(
                        self.colony, self.author, self.reviewer, "Review the evidence.",
                        json.dumps(primary), primary_ref, client=client, model=model,
                        holdout_cases_json=json.dumps(held), holdout_dataset_ref=held_ref)
                self.assertEqual(client.calls, 0)
                with self.colony._db() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM colony_feedback").fetchone()[0], 0)

    def test_candidate_evaluation_rejects_sensitive_dataset_metadata(self):
        client = FakeClient()
        with self.assertRaises(ValueError):
            evaluate_lesson_candidate(
                self.colony, self.author, LESSON,
                tuple(BenchmarkCase(f"case-{i}", f"Prompt {i}", "improved")
                      for i in range(5)), client=client, model="mock",
                dataset_ref="gsk_" + "a" * 24)
        self.assertEqual(client.calls, 0)

    def test_cycle_reports_both_pass_evidence_for_primary_and_holdout(self):
        client = FakeClient()
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer, "Review the evidence.",
            self.cases_json(), "safe-v1", client=client, model="mock",
            holdout_cases_json=self.cases_json().replace("Prompt ", "Held question "),
            holdout_dataset_ref="safe-v2")
        self.assertEqual(result["status"], "review_pending")
        self.assertEqual(client.calls, 44)
        for report in (result["benchmark"], result["holdout_benchmark"]):
            self.assertIs(report.get("comparison_reliable"), True)
            self.assertEqual(report.get("repeat_delta"), 1.0)
            self.assertEqual(report.get("repeat_metrics", {}).get("candidate", {}).get("both_passes_passed"), 5)
        with self.colony._db() as db:
            row = db.execute("SELECT evidence,accepted FROM colony_feedback WHERE id=?",
                             (result["feedback_id"],)).fetchone()
        self.assertIn("candidate_both_passes=5/5", row["evidence"])
        self.assertIn("holdout_candidate_both_passes=5/5", row["evidence"])
        self.assertEqual(row["accepted"], 0)

    def test_memory_change_during_candidate_benchmark_aborts_proposal(self):
        feedback_id = self.colony.feedback(self.author, "Research evidence",
            "Use the approved fixture procedure.", "fixture evidence", accepted=True)
        client = FakeClient()
        original = client.chat
        def mutate_on_first_benchmark_call(model, system, prompt):
            result = original(model, system, prompt)
            if client.calls == 5:
                self.colony.withdraw_feedback(self.author, feedback_id, approved=True)
            return result
        client.chat = mutate_on_first_benchmark_call
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer, "Review the evidence.",
            self.cases_json(), "safe-v1", client=client, model="mock",
            holdout_cases_json=self.cases_json().replace("Prompt ", "Held question "),
            holdout_dataset_ref="safe-v2")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["failure_stage"], "candidate_or_benchmark")
        self.assertIsNone(result["feedback_id"])
        self.assertEqual(client.calls, 5)
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT id,accepted FROM colony_feedback").fetchone()["id"],
                             feedback_id)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM colony_feedback").fetchone()[0], 1)

    def test_direct_candidate_evaluation_rejects_even_withdrawal_and_reapproval(self):
        feedback_id = self.colony.feedback(self.author, "Research evidence",
            "Use the approved fixture procedure.", "fixture evidence", accepted=True)
        client = FakeClient()
        original = client.chat
        def mutate_and_restore(model, system, prompt):
            result = original(model, system, prompt)
            if client.calls == 1:
                self.colony.withdraw_feedback(self.author, feedback_id, approved=True)
                self.colony.approve_feedback(feedback_id, approved=True, agent_id=self.author)
            return result
        client.chat = mutate_and_restore
        with self.assertRaisesRegex(RuntimeError, "Memory changed"):
            evaluate_lesson_candidate(
                self.colony, self.author, LESSON,
                tuple(BenchmarkCase(f"case-{i}",f"Research evidence Prompt {i}","improved")
                      for i in range(5)),
                client=client,model="mock",dataset_ref="safe-v1")
        self.assertEqual(client.calls, 1)

    def test_memory_change_at_proposal_save_boundary_blocks_stale_candidate(self):
        existing = self.colony.feedback(self.author, "Research evidence",
            "Use approved fixture procedure.", "fixture evidence", accepted=True)
        original = self.colony.feedback
        injected = []
        def change_before_insert(*args, **kwargs):
            self.colony.withdraw_feedback(self.author, existing, approved=True)
            injected.append(True)
            return original(*args, **kwargs)
        client = FakeClient()
        with patch.object(self.colony, "feedback", side_effect=change_before_insert):
            result = run_bounded_improvement_cycle(
                self.colony, self.author, self.reviewer, "Review the evidence.",
                self.cases_json(), "safe-v1", client=client, model="mock",
                holdout_cases_json=self.cases_json().replace("Prompt ", "Held question "),
                holdout_dataset_ref="safe-v2")
        self.assertEqual(injected, [True])
        self.assertEqual(client.calls, 44)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["failure_stage"], "proposal_save")
        self.assertIsNone(result["feedback_id"])
        with self.colony._db() as db:
            self.assertEqual([tuple(row) for row in db.execute(
                "SELECT id,accepted FROM colony_feedback")], [(existing,0)])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

    def test_pending_candidate_rejects_changed_memory_after_reopen(self):
        existing = self.colony.feedback(self.author, "Research evidence",
            "Use approved fixture procedure.", "fixture evidence", accepted=True)
        client = FakeClient()
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer, "Review the evidence.",
            self.cases_json(), "safe-v1", client=client, model="mock",
            holdout_cases_json=self.cases_json().replace("Prompt ", "Held question "),
            holdout_dataset_ref="safe-v2")
        self.assertEqual(result["status"], "review_pending")
        self.assertEqual(client.calls,44)
        candidate = result["feedback_id"]
        self.colony.withdraw_feedback(self.author, existing, approved=True)
        reopened = AgentColony(self.colony.path)
        with self.assertRaisesRegex(ValueError, "Memory context changed"):
            reopened.approve_feedback(candidate, approved=True, agent_id=self.author)
        with reopened._db() as db:
            self.assertEqual([tuple(row) for row in db.execute(
                "SELECT id,accepted FROM colony_feedback ORDER BY id")],
                [(existing,0),(candidate,0)])

    def test_pending_candidate_can_be_approved_after_unrelated_pending_insert(self):
        result = run_bounded_improvement_cycle(
            self.colony, self.author, self.reviewer, "Review the evidence.",
            self.cases_json(), "safe-v1", client=FakeClient(), model="mock",
            holdout_cases_json=self.cases_json().replace("Prompt ", "Held question "),
            holdout_dataset_ref="safe-v2")
        self.assertEqual(result["status"], "review_pending")
        self.colony.feedback(self.author,"unrelated","Unapproved note","fixture pending")
        reopened = AgentColony(self.colony.path)
        self.assertEqual(reopened.approve_feedback(result["feedback_id"],approved=True,
                                                   agent_id=self.author)["status"],"accepted")

    def test_legacy_benchmark_candidate_requires_new_evaluation(self):
        evidence = ("benchmark_sha256=" + "a"*64 +
                    "; candidate=5/5; baseline=0/5; holdout_sha256=" + "b"*64 +
                    "; holdout_candidate=5/5; holdout_baseline=0/5; regressions=0; model=fixture; review=legacy")
        pending = self.colony.feedback(self.author,"legacy task",LESSON,evidence)
        accepted = self.colony.feedback(self.author,"already approved","Previously approved fixture",evidence,accepted=True)
        manual = self.colony.feedback(self.author,"manual task","Manual fixture lesson","Reviewed source reference")
        reopened = AgentColony(self.colony.path)
        before = reopened.lessons(self.author)
        with self.assertRaisesRegex(ValueError,"Memory context missing"):
            reopened.approve_feedback(pending,approved=True,agent_id=self.author)
        self.assertEqual(reopened.lessons(self.author),before)
        self.assertEqual(reopened.approve_feedback(accepted,approved=True,agent_id=self.author)["status"],"already_accepted")
        self.assertEqual(reopened.approve_feedback(manual,approved=True,agent_id=self.author)["status"],"accepted")
        with reopened._db() as db:
            row=db.execute("SELECT accepted,evidence FROM colony_feedback WHERE id=?",(pending,)).fetchone()
            self.assertEqual((row["accepted"],row["evidence"]),(0,evidence))


if __name__ == "__main__":
    unittest.main()
