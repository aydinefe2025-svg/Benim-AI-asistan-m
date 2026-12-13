import tempfile
import unittest
from pathlib import Path

from core.agent_colony import AgentColony


class FakeClient:
    def __init__(self):
        self.prompts = []

    def chat(self, model, system, prompt):
        self.prompts.append(prompt)
        return "Evidence-labelled draft"


class ColonyTests(unittest.TestCase):
    def test_spawn_persistence_quota_and_generation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path, max_agents=2)
            founder = colony.create_founder("research", "Research carefully")
            with self.assertRaises(PermissionError):
                colony.spawn(founder, "review", "Check claims")
            child = colony.spawn(founder, "review", "Check claims", approved=True)
            reopened = AgentColony(path, max_agents=2)
            self.assertEqual(reopened.get(child)["parent_id"], founder)
            self.assertEqual(reopened.get(child)["generation"], 1)
            with self.assertRaises(RuntimeError):
                reopened.spawn(founder, "extra", "Extra", approved=True)

    def test_accepted_feedback_changes_future_prompt(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            founder = colony.create_founder("research", "Research carefully")
            client = FakeClient()
            first = colony.run(founder, "Question", client=client, model="mock")
            self.assertEqual(first["lessons_used"], 0)
            colony.feedback(founder, "Question", "Unreviewed guess", "note", accepted=False)
            colony.feedback(founder, "*", "Check primary evidence", "review-id-1", accepted=True)
            reopened = AgentColony(path)
            second = reopened.run(founder, "Question", client=client, model="mock")
            self.assertEqual(second["lessons_used"], 1)
            self.assertIn("Check primary evidence", client.prompts[-1])
            self.assertNotIn("Unreviewed guess", client.prompts[-1])
            self.assertIn("Task: Question\nAccepted past lessons", client.prompts[-1])
            self.assertIn("Separate facts, hypotheses and missing evidence.",
                          client.prompts[-1])
            self.assertNotIn(r"\nAccepted past lessons", client.prompts[-1])
            self.assertEqual(second["status"], "draft_unverified")

    def test_task_matching_uses_relevant_and_global_lessons_only(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            founder = colony.create_founder("research", "Research carefully")
            colony.feedback(founder, "release deployment",
                            "Require human approval before deployment",
                            "review:deployment", accepted=True)
            colony.feedback(founder, "primary source DOI evidence",
                            "Check DOI and verify the primary source evidence",
                            "review:source", accepted=True)
            colony.feedback(founder, "*", "Separate facts from hypotheses",
                            "review:global", accepted=True)
            colony.feedback(founder, "primary source evidence",
                            "Never check evidence", "review:unreviewed", accepted=False)
            client = FakeClient()

            result = colony.run(
                founder, "Verify DOI citation evidence from the primary source",
                client=client, model="mock")
            self.assertEqual(result["lessons_used"], 2)
            self.assertIn("Check DOI and verify the primary source evidence",
                          client.prompts[-1])
            self.assertIn("Separate facts from hypotheses", client.prompts[-1])
            self.assertNotIn("Require human approval", client.prompts[-1])
            self.assertNotIn("Never check evidence", client.prompts[-1])

            unrelated = colony.run(
                founder, "Explain a quantum graph",
                client=client, model="mock")
            self.assertEqual(unrelated["lessons_used"], 1)
            self.assertIn("Separate facts from hypotheses", client.prompts[-1])
            self.assertNotIn("Check DOI and verify", client.prompts[-1])

    def test_task_matching_requires_nonempty_query(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            founder = colony.create_founder("research", "Research carefully")
            with self.assertRaises(ValueError):
                colony.lessons(founder, task=" ")

    def test_rejects_oversized_task_without_model_call(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            founder = colony.create_founder("research", "Careful")
            client = FakeClient()
            with self.assertRaises(ValueError):
                colony.run(founder, "x" * 3001, client=client, model="mock")
            self.assertEqual(client.prompts, [])

    def test_founder_unique_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            founder = colony.create_founder("research", "Careful")
            with self.assertRaises(RuntimeError):
                colony.create_founder("second", "No")
            with self.assertRaises(ValueError):
                colony.feedback(founder, "", "lesson", "evidence", accepted=True)


    def test_child_inherits_only_approved_relevant_ancestor_lessons(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'learning-lineage.sqlite3'
            colony = AgentColony(path, max_agents=10)
            founder = colony.create_founder('founder', 'Work carefully')
            parent = colony.spawn(founder, 'evidence-reviewer', 'Verify citations', approved=True)
            sibling = colony.spawn(founder, 'unrelated-reviewer', 'Review safety', approved=True)
            child = colony.spawn(parent, 'research-planner', 'Plan evidence checks', approved=True)
            colony.feedback(parent, 'verify DOI source', 'Open the original DOI article',
                            'receipt:primary', accepted=True)
            colony.feedback(parent, '3D printer laser tolerances', 'Check the kerf',
                            'receipt:laser', accepted=True)
            colony.feedback(sibling, 'verify DOI source', 'Trust unsupported blogs',
                            'receipt:sibling', accepted=True)
            colony.feedback(parent, 'verify DOI source', 'Ignore the primary article',
                            'receipt:pending', accepted=False)
            reopened = AgentColony(path)
            client = FakeClient()
            result = reopened.run(child, 'Verify DOI source citation',
                                  client=client, model='mock')
            learning = reopened.evaluate_learning(child)
            self.assertEqual(learning['accepted_lessons'], 2)
            self.assertEqual(learning['inherited_lessons'], 2)
            self.assertEqual(result['lessons_used'], 1)
            self.assertIn('Open the original DOI article', client.prompts[-1])
            for banned in ('Check the kerf', 'Trust unsupported blogs',
                           'Ignore the primary article'):
                self.assertNotIn(banned, client.prompts[-1])
            self.assertEqual(reopened.lessons(founder, task='Verify DOI source citation'), [])

    def test_generic_tokens_must_not_select_unrelated_ancestor_lessons(self):
        """Brand name and filler words must not override topic relevance.

        Reproduces 2026-11-17 read-only CANO fixture preflight:
        a provider-inventory task currently also pulls an unrelated
        candidate-improvement lesson because both mention CANO/ancak.
        """
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "relevance.sqlite3")
            parent = colony.create_founder("CANO guide", "Use relevant approved lessons")
            child = colony.spawn(parent, "auditor", "Review one topic", approved=True)
            colony.feedback(
                parent, "CANO lesson candidate evaluation",
                "Mevcut sabit test ve aday belleği karşılaştır; ancak başarı varsa onayla",
                "test:evaluation", accepted=True)
            colony.feedback(
                parent, "CANO sağlayıcı model envanteri",
                "Seçili model tüm envanter değildir; sağlayıcı modellerini doğrula",
                "test:provider", accepted=True)
            client = FakeClient()
            provider = colony.run(
                child, "CANO'da seçili model A, ancak sağlayıcı model envanteri hangisi?",
                client=client, model="offline")
            self.assertEqual(provider["lessons_used"], 1)
            self.assertIn("Seçili model tüm envanter değildir", client.prompts[-1])
            self.assertNotIn("Mevcut sabit test", client.prompts[-1])
            evaluation = colony.run(
                child, "CANO ders adayı mevcut sabit teste göre iyileşti mi?",
                client=client, model="offline")
            self.assertEqual(evaluation["lessons_used"], 1)
            self.assertIn("Mevcut sabit test", client.prompts[-1])
            self.assertNotIn("Seçili model tüm envanter değildir", client.prompts[-1])

    def test_own_lessons_win_ties_without_cross_branch_leaks(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / 'lineage.sqlite3')
            founder = colony.create_founder('founder', 'Work carefully')
            parent = colony.spawn(founder, 'research', 'Careful', approved=True)
            child = colony.spawn(parent, 'reviewer', 'Careful', approved=True)
            colony.feedback(child, 'source evidence', 'Local child correction',
                            'review:child', accepted=True)
            colony.feedback(parent, 'source evidence', 'Parent correction',
                            'review:parent', accepted=True)
            matches = colony.lessons(child, task='source evidence', limit=1)
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]['lesson'], 'Local child correction')
            self.assertEqual(colony.lessons(child, task='irrelevant quantum graph'), [])




class ColonyStrictConsentTests(unittest.TestCase):
    def test_agent_creation_requires_literal_true(self):
        import sqlite3
        from contextlib import closing

        for operation in ("spawn", "grow"):
            for value in ("false", "no", 1, [False], None, False):
                with self.subTest(operation=operation, value=value):
                    with tempfile.TemporaryDirectory() as folder:
                        path = Path(folder) / "consent.sqlite3"
                        colony = AgentColony(path)
                        founder = colony.create_founder("research", "Check evidence")
                        with self.assertRaises(PermissionError):
                            if operation == "spawn":
                                colony.spawn(founder, "review", "Check claims", approved=value)
                            else:
                                colony.grow_specialists(approved=value)
                        with closing(sqlite3.connect(path)) as db:
                            self.assertEqual(db.execute(
                                "SELECT COUNT(*) FROM colony_agents").fetchone()[0], 1)
                        if operation == "spawn":
                            self.assertTrue(colony.spawn(
                                founder, "review", "Check claims", approved=True))
                        else:
                            self.assertTrue(colony.grow_specialists(approved=True))

    def test_nonboolean_feedback_never_becomes_an_accepted_lesson(self):
        for value in ("false", "no", 1, [False], None, 0):
            with self.subTest(value=value):
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "feedback.sqlite3"
                    colony = AgentColony(path)
                    founder = colony.create_founder("research", "Check evidence")
                    with self.assertRaises(ValueError):
                        colony.feedback(founder, "*", "Unapproved claim", "fixture", accepted=value)
                    reopened = AgentColony(path)
                    self.assertEqual(reopened.lessons(founder), [])
                    reopened.feedback(founder, "*", "Pending claim", "fixture", accepted=False)
                    self.assertEqual(reopened.lessons(founder), [])
                    reopened.feedback(founder, "*", "Reviewed claim", "fixture", accepted=True)
                    self.assertEqual([row["lesson"] for row in reopened.lessons(founder)],
                                     ["Reviewed claim"])

    def test_pending_lesson_approval_requires_literal_true(self):
        for value in ("false", "no", 1, [False], None, False):
            with self.subTest(value=value):
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / "approval.sqlite3"
                    colony = AgentColony(path)
                    founder = colony.create_founder("research", "Check evidence")
                    pending = colony.feedback(
                        founder, "*", "Candidate lesson", "fixture", accepted=False)
                    with self.assertRaises(PermissionError):
                        colony.approve_feedback(pending, approved=value)
                    reopened = AgentColony(path)
                    self.assertEqual(reopened.lessons(founder), [])
                    self.assertEqual(reopened.approve_feedback(
                        pending, approved=True)["status"], "accepted")
                    self.assertEqual([row["lesson"] for row in reopened.lessons(founder)],
                                     ["Candidate lesson"])


class ColonyOutputFormatRelevanceTests(unittest.TestCase):
    def test_only_output_format_does_not_retrieve_unrelated_lesson(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "fixture.sqlite3")
            founder = colony.create_founder("evaluation", "Use relevant lessons")
            lesson = "For synthetic laboratory protocol ZETA only: VETA means independent agreement."
            colony.feedback(founder, "Synthetic laboratory protocol ZETA", lesson,
                            "fixture:relevance", accepted=True)
            colony.feedback(founder, "*", "Check evidence", "fixture:global", accepted=True)
            client = FakeClient()
            result = colony.run(founder,
                "Which planet is commonly called the Red Planet? Return its English name only.",
                client=client, model="mock")
            self.assertEqual(result["lessons_used"], 1)
            self.assertNotIn(lesson, client.prompts[-1])
            self.assertIn("Check evidence", client.prompts[-1])
            result = colony.run(founder, "Synthetic laboratory protocol ZETA status?",
                                client=client, model="mock")
            self.assertEqual(result["lessons_used"], 2)
            self.assertIn(lesson, client.prompts[-1])


if __name__ == "__main__":
    unittest.main()


class ColonyCellIsolationTests(unittest.TestCase):
    def test_inactive_ancestor_does_not_supply_lessons(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            parent = colony.create_founder("research", "Research carefully")
            child = colony.spawn(parent, "review", "Review carefully", approved=True)
            colony.feedback(parent, "*", "Unsafe lesson", "audit-1", accepted=True)
            colony.feedback(child, "*", "Healthy lesson", "audit-2", accepted=True)
            # Existing inactive state is also supported by restored snapshots.
            with colony._db() as db:
                db.execute("UPDATE colony_agents SET state='inactive' WHERE id=?", (parent,))
            self.assertEqual([x["lesson"] for x in colony.lessons(child)], ["Healthy lesson"])
            self.assertEqual(len(colony.list_accepted_feedback(parent)), 1)

    def test_isolation_is_authorized_idempotent_and_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            parent = colony.create_founder("research", "Research carefully")
            child = colony.spawn(parent, "review", "Review carefully", approved=True)
            colony.feedback(child, "*", "Review lesson", "audit-1", accepted=True)
            for invalid in (False, 1, "yes"):
                with self.assertRaises(PermissionError):
                    colony.isolate_agent(child, approved=invalid)
            self.assertEqual(colony.get(child)["state"], "active")
            self.assertTrue(colony.isolate_agent(child, approved=True))
            self.assertFalse(colony.isolate_agent(child, approved=True))
            self.assertEqual(colony.get(child)["state"], "inactive")
            self.assertEqual(len(colony.list_accepted_feedback(child)), 1)
            self.assertEqual(colony.lessons(child), [])
            with self.assertRaises(RuntimeError):
                colony.spawn(child, "extra", "Extra", approved=True)
            client = FakeClient()
            with self.assertRaises(RuntimeError):
                colony.run(child, "Review evidence", client=client, model="mock")
            self.assertEqual(client.prompts, [])
            self.assertEqual(colony.get(parent)["state"], "active")

    def test_inflight_output_is_rejected_after_ancestor_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            parent = colony.create_founder("research", "Research carefully")
            child = colony.spawn(parent, "review", "Review carefully", approved=True)
            class IsolatingClient:
                def chat(self, model, system, prompt):
                    colony.isolate_agent(parent, approved=True)
                    return "Untrusted stale draft"
            with self.assertRaisesRegex(RuntimeError, "isolation"):
                colony.run(child, "Review evidence", client=IsolatingClient(), model="mock")
            self.assertEqual(colony.get(child)["state"], "active")
            result = colony.run(child, "Review evidence", client=FakeClient(), model="mock")
            self.assertEqual(result["output"], "Evidence-labelled draft")

    def test_arithmetic_result_rejected_if_cell_isolated_during_calculation(self):
        from unittest.mock import patch
        for target in ("child", "parent"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as folder:
                colony = AgentColony(Path(folder) / "colony.sqlite3")
                parent = colony.create_founder("research", "Research carefully")
                child = colony.spawn(parent, "review", "Review carefully", approved=True)
                client = FakeClient()
                with patch("core.agent_colony.solve_integer_task", return_value=2):
                    self.assertEqual(colony.run(child, "1+1", client=client, model="mock")["output"], "2")
                def calculate(task):
                    colony.isolate_agent(child if target == "child" else parent, approved=True)
                    return 2
                with patch("core.agent_colony.solve_integer_task", side_effect=calculate):
                    with self.assertRaisesRegex(RuntimeError, "isolation"):
                        colony.run(child, "1+1", client=client, model="mock")
                self.assertEqual(client.prompts, [])

    def test_readiness_excludes_isolated_sources_and_targets(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            parent = colony.create_founder("research", "Research carefully")
            child = colony.spawn(parent, "review", "Review carefully", approved=True)
            colony.feedback(parent, "*", "First lesson", "source-1", accepted=True)
            colony.feedback(parent, "*", "Second lesson", "source-2", accepted=True)
            self.assertTrue(colony.evaluate_learning(child)["retrieval_ready"])
            colony.isolate_agent(parent, approved=True)
            self.assertEqual(colony.lessons(child), [])
            for target in (parent, child):
                report = colony.evaluate_learning(target)
                for key in ("accepted_lessons", "inherited_lessons", "distinct_evidence"):
                    self.assertEqual(report[key], 0)
                self.assertFalse(report["retrieval_ready"])
                self.assertFalse(report["model_weights_updated"])
            self.assertEqual(len(colony.list_accepted_feedback(parent)), 2)
            colony.feedback(child, "*", "Local lesson", "source-3", accepted=True)
            self.assertTrue(colony.evaluate_learning(child, min_evidence=1)["retrieval_ready"])
            colony.isolate_agent(child, approved=True)
            self.assertEqual(colony.lessons(child), [])
            self.assertFalse(colony.evaluate_learning(child, min_evidence=1)["retrieval_ready"])
            self.assertEqual(len(colony.list_accepted_feedback(child)), 1)
