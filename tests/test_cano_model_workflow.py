import unittest
from core import cano_offline_workspace as w


class ModelWorkflowTests(unittest.TestCase):
    def test_real_chain(self):
        calls = []
        def planner(system, goal):
            calls.append((system, goal))
            return '[{"id":"first","tool":"interval_difference","args":[[10,12],[3,5]]},{"id":"second","tool":"interval_difference","args":[{"ref":"first","field":"difference"},[1,2]]}]'
        self.assertTrue(callable(getattr(w, "run_model_workflow", None)))
        receipt = w.run_model_workflow("Compute two interval differences", planner)
        self.assertEqual(receipt["steps"][0]["result"]["difference"], [5, 9])
        self.assertEqual(receipt["steps"][1]["result"]["difference"], [3, 8])
        self.assertEqual(receipt["provider_calls"], 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(receipt["plan"][0]["tool"], "interval_difference")
        self.assertIn("interval_difference", calls[0][0])

    def test_reject_invalid_plans(self):
        for bad in ('[{"id":"a","tool":"unknown_tool","args":[]}]',
                    'not json',
                    '[{"id":"a","tool":"solve_linear","args":[3,2]}]',
                    '[]'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                w.run_model_workflow("test goal", lambda s, g: bad)

    def test_explicit_command(self):
        self.assertEqual(w.parse_model_workflow_request("CANO calistir: test"), "test")
        self.assertEqual(w.parse_model_workflow_request("CANO çalıştır: test"), "test")
        self.assertIsNone(w.parse_model_workflow_request("CANO nedir?"))
        self.assertIsNone(w.parse_model_workflow_request("CANO calistir bu isi"))

    def test_empty_goal_never_calls_model(self):
        with self.assertRaises(ValueError):
            w.run_model_workflow("  ", lambda s,g: self.fail("unexpected model call"))


if __name__ == "__main__":
    unittest.main()
