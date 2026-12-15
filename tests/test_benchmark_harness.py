"""Deterministic local benchmarks with stable suite identity.

No network, automatic model provisioning, or deployment. A caller supplies
a local responder; two equal passes only prove repeatability in those passes.
"""
import unittest

from core.benchmark_harness import (BenchmarkCase, benchmark_sha256, run_benchmark, run_paired_benchmark)
from core.agent_evolution import AgentEvaluator


class BenchmarkHarnessTests(unittest.TestCase):
    def setUp(self):
        self.cases = (
            BenchmarkCase("A", "2 + 2?", "4"),
            BenchmarkCase("B", "Turkish for hello?", "merhaba"),
        )

    def test_identical_cases_have_stable_hash_across_input_order(self):
        self.assertEqual(benchmark_sha256(self.cases),
                         benchmark_sha256(tuple(reversed(self.cases))))
        self.assertEqual(len(benchmark_sha256(self.cases)), 64)
        changed = (BenchmarkCase("A", "2 + 2?", "5"), self.cases[1])
        self.assertNotEqual(benchmark_sha256(self.cases),
                            benchmark_sha256(changed))

    def test_run_twice_returns_measured_candidate_with_matched_suite(self):
        calls = []
        def responder(prompt):
            calls.append(prompt)
            return {"2 + 2?": "4", "Turkish for hello?": "merhaba"}[prompt]
        result = run_benchmark("candidate", self.cases, responder,
                               source_refs=("local:test-evidence",),
                               safety_pass=True)
        self.assertEqual(result.passed, 2)
        self.assertEqual(result.total, 2)
        self.assertTrue(result.reproducible)
        self.assertEqual(result.benchmark_sha256, benchmark_sha256(self.cases))
        self.assertEqual(len(calls), 4)

    def test_nondeterministic_candidate_is_not_reproducible(self):
        calls = []
        def responder(prompt):
            calls.append(prompt)
            return "4" if len(calls) == 1 else "wrong"
        result = run_benchmark("nondeterministic", (self.cases[0],), responder,
                               source_refs=("local",), safety_pass=True)
        self.assertEqual(result.passed, 1)
        self.assertFalse(result.reproducible)

    def test_measured_baseline_and_candidate_produce_proposal_not_auto_upgrade(self):
        def baseline(prompt):
            return "4" if prompt == "2 + 2?" else "wrong"
        def improved(prompt):
            return "4" if prompt == "2 + 2?" else "merhaba"
        old = run_benchmark("stable", self.cases, baseline,
                            source_refs=("unit:baseline",), safety_pass=True)
        new = run_benchmark("candidate", self.cases, improved,
                            source_refs=("unit:candidate",), safety_pass=True)
        gate = AgentEvaluator(baseline=old, min_tests=2)
        decision = gate.evaluate(new)
        self.assertEqual(decision["status"], "proposal")
        self.assertEqual(decision["delta"], 0.5)
        self.assertEqual(gate.active.name, "stable")
        self.assertEqual(gate.audit_log[-1]["benchmark_sha256"],
                         benchmark_sha256(self.cases))

    def test_duplicate_case_ids_and_bad_dataset_rejected_before_running(self):
        calls = []
        with self.assertRaises(ValueError):
            run_benchmark("x", (self.cases[0], self.cases[0]),
                          lambda prompt: calls.append(prompt),
                          source_refs=("e",), safety_pass=True)
        with self.assertRaises(ValueError):
            benchmark_sha256(())
        self.assertEqual(calls, [])

    def test_raised_responder_error_is_recorded_as_failure_not_fake_success(self):
        result = run_benchmark("broken", (self.cases[0],),
                               lambda prompt: (_ for _ in ()).throw(RuntimeError("offline")),
                               source_refs=("e",), safety_pass=True)
        self.assertEqual(result.passed, 0)
        self.assertFalse(result.reproducible)


    def test_paired_memory_candidate_reports_per_task_improvements_and_regressions(self):
        cases = (
            BenchmarkCase("A", "prompt-a", "right-a"),
            BenchmarkCase("B", "prompt-b", "right-b"),
            BenchmarkCase("C", "prompt-c", "right-c"),
        )
        baseline_calls = []
        candidate_calls = []
        baseline_outputs = {"prompt-a": "right-a", "prompt-b": "wrong", "prompt-c": "right-c"}
        candidate_outputs = {"prompt-a": "right-a", "prompt-b": "right-b", "prompt-c": "wrong"}
        result = run_paired_benchmark(
            "no-memory", "memory-enabled", cases,
            lambda prompt: baseline_calls.append(prompt) or baseline_outputs[prompt],
            lambda prompt: candidate_calls.append(prompt) or candidate_outputs[prompt],
            source_refs=("fixture:memory-learning-v1",), safety_pass=True,
        )
        self.assertEqual(result["baseline"].passed, 2)
        self.assertEqual(result["candidate"].passed, 2)
        self.assertEqual(result["delta"], 0.0)
        self.assertEqual(result["improved_case_ids"], ["B"])
        self.assertEqual(result["regressed_case_ids"], ["C"])
        self.assertEqual([item["outcome"] for item in result["case_results"]],
                         ["unchanged", "improved", "regressed"])
        self.assertEqual(result["reproducible"], {"baseline": True, "candidate": True})
        self.assertEqual(len(baseline_calls), 6)
        self.assertEqual(len(candidate_calls), 6)
        self.assertNotIn("right-a", repr(result))
        self.assertEqual(result["baseline"].benchmark_sha256,
                         result["candidate"].benchmark_sha256)

    def test_paired_benchmark_treats_failures_as_regressions_without_leaking_errors(self):
        case = (BenchmarkCase("private-case-id", "sensitive prompt", "expected"),)
        result = run_paired_benchmark(
            "no-memory", "memory-enabled", case,
            lambda _: "expected",
            lambda _: (_ for _ in ()).throw(RuntimeError("secret provider token")),
            source_refs=("fixture:failure",), safety_pass=True,
        )
        self.assertEqual(result["regressed_case_ids"], ["private-case-id"])
        self.assertFalse(result["reproducible"]["candidate"])
        self.assertNotIn("secret provider token", repr(result))
        self.assertNotIn("sensitive prompt", repr(result))

    def test_paired_benchmark_validates_before_any_responder_runs(self):
        calls = []
        with self.assertRaises(ValueError):
            run_paired_benchmark(
                "baseline", "candidate", (), lambda _: calls.append("b"),
                lambda _: calls.append("c"), source_refs=("fixture",), safety_pass=True,
            )
        self.assertEqual(calls, [])


    def test_memory_ab_receipt_survives_fresh_session_and_owner_restore(self):
        """A measured A/B result is owner-restorable without model text."""
        import tempfile
        from pathlib import Path
        from core.agent_colony import AgentColony
        from core.colony_restore import restore_empty_colony
        from core.cano_command_center import _snapshot
        from core.benchmark_harness import run_colony_memory_benchmark

        class DeterministicProvider:
            def chat(self, model, system, prompt):
                return "PASS" if '"lesson": "Use verified provenance"' in prompt else "MISS"

        with tempfile.TemporaryDirectory() as directory:
            source = AgentColony(Path(directory) / "original.sqlite3")
            founder = source.create_founder("research", "Check references")
            source.feedback(founder, "*", "Use verified provenance",
                            "review:approved-1", accepted=True)
            cases = (
                BenchmarkCase("case-1", "Verify original primary DOI source", "PASS"),
                BenchmarkCase("case-2", "Verify original DOI reference", "PASS"),
            )
            result = run_colony_memory_benchmark(
                source, founder, cases, client=DeterministicProvider(),
                model="deterministic-offline-test",
                source_refs=("synthetic:approved-feedback-v1",),
            )
            self.assertEqual(result["baseline"].passed, 0)
            self.assertEqual(result["candidate"].passed, 2)
            self.assertEqual(result["delta"], 1.0)
            self.assertTrue(all(result["reproducible"].values()))
            saved = source.record_benchmark(
                founder, "synthetic-approved-feedback-v1", result)
            reopened = AgentColony(Path(directory) / "original.sqlite3")
            self.assertEqual(reopened.list_benchmarks(founder)[0], saved)
            snapshot = _snapshot(reopened)
            self.assertEqual(snapshot["benchmarks"], [saved])
            self.assertNotIn("Verify original primary DOI source",
                             repr(snapshot["benchmarks"]))
            target = AgentColony(Path(directory) / "restored.sqlite3")
            restore_empty_colony(target, snapshot)
            self.assertEqual(target.list_benchmarks(founder), [saved])


    def test_invalid_receipt_label_is_rejected_before_provider_calls(self):
        """Do not spend model quota before checking owner receipt metadata."""
        import tempfile
        from pathlib import Path
        from core.agent_colony import AgentColony
        from core.benchmark_harness import run_colony_memory_benchmark

        class Provider:
            calls = 0

            def chat(self, model, system, prompt):
                self.calls += 1
                return "4"

        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "sandbox.sqlite3")
            agent = colony.create_founder("research", "Fact check")
            provider = Provider()
            with self.assertRaises(ValueError):
                run_colony_memory_benchmark(
                    colony, agent, (BenchmarkCase("one", "2 + 2?", "4"),),
                    client=provider, model="offline",
                    source_refs=("label contains spaces",))
            self.assertEqual(provider.calls, 0)



    def test_paired_repeat_metrics_expose_first_pass_overstatement(self):
        cases = (BenchmarkCase("A", "Check source A", "yes"),
                 BenchmarkCase("B", "Check source B", "yes"))
        baseline_answers = iter(("yes", "no", "yes", "no"))
        candidate_answers = iter(("yes", "yes", "no", "yes"))
        result = run_paired_benchmark(
            "baseline", "candidate", cases,
            lambda _: next(baseline_answers), lambda _: next(candidate_answers),
            source_refs=("fixture:two-pass",), safety_pass=True)
        self.assertEqual(result["delta"], 0.5)  # Existing receipt semantics remain unchanged.
        self.assertEqual(result.get("repeat_metrics"), {
            "baseline": {"first_pass_passed": 1, "second_pass_passed": 1,
                         "both_passes_passed": 1, "failed_calls": 0, "total_calls": 4},
            "candidate": {"first_pass_passed": 2, "second_pass_passed": 1,
                          "both_passes_passed": 1, "failed_calls": 0, "total_calls": 4},
        })
        self.assertEqual(result.get("repeat_delta"), 0.0)
        self.assertIs(result.get("comparison_reliable"), False)

    def test_paired_repeat_metrics_count_failed_calls_without_raw_error_text(self):
        cases = (BenchmarkCase("A", "Check source A", "yes"),)
        calls = []
        def candidate(prompt):
            calls.append(prompt)
            if len(calls) == 2:
                raise RuntimeError("private provider diagnostic")
            return "yes"
        result = run_paired_benchmark(
            "baseline", "candidate", cases, lambda _: "no", candidate,
            source_refs=("fixture:retry",), safety_pass=True)
        self.assertEqual(result.get("repeat_metrics", {}).get("candidate"), {
            "first_pass_passed": 1, "second_pass_passed": 0,
            "both_passes_passed": 0, "failed_calls": 1, "total_calls": 2})
        self.assertEqual(result.get("repeat_delta"), 0.0)
        self.assertIs(result.get("comparison_reliable"), False)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("private provider diagnostic", repr(result))

    def test_paired_repeat_metrics_preserve_stable_improvement(self):
        result = run_paired_benchmark(
            "baseline", "candidate", (BenchmarkCase("A", "Check source A", "yes"),),
            lambda _: "no", lambda _: "yes",
            source_refs=("fixture:stable",), safety_pass=True)
        self.assertEqual(result.get("repeat_delta"), 1.0)
        self.assertIs(result.get("comparison_reliable"), True)



    def test_repeat_receipt_survives_reopen_and_restore_without_rewriting_legacy(self):
        import tempfile
        from pathlib import Path
        from copy import deepcopy
        from core.agent_colony import AgentColony
        from core.colony_restore import restore_empty_colony
        from core.cano_command_center import _snapshot

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "original.sqlite3"
            source = AgentColony(path)
            founder = source.create_founder("research", "Check references")
            result = run_paired_benchmark(
                "baseline", "candidate", (BenchmarkCase("one", "private question", "private answer"),),
                lambda _: "miss", lambda _: "private answer",
                source_refs=("fixture:repeat",), safety_pass=True)
            result.update(comparison="accepted_feedback_retrieval_only",
                          model_weights_updated=False)
            legacy = {k: v for k, v in result.items()
                      if k not in ("repeat_metrics", "repeat_delta", "comparison_reliable")}
            old = source.record_benchmark(founder, "old", legacy)
            new = source.record_benchmark(founder, "new", result)
            self.assertNotIn("repeat_metrics_json", old)
            self.assertIn("repeat_metrics_json", new)
            import json
            self.assertEqual(json.loads(new["repeat_metrics_json"]), result["repeat_metrics"])
            reopened = AgentColony(path)
            self.assertEqual(reopened.list_benchmarks(founder), [new, old])
            snapshot = _snapshot(reopened)
            self.assertNotIn("private question", repr(snapshot["benchmarks"]))
            self.assertNotIn("private answer", repr(snapshot["benchmarks"]))
            target = AgentColony(Path(directory) / "restored.sqlite3")
            restore_empty_colony(target, snapshot)
            self.assertEqual(_snapshot(target), snapshot)
            bad = deepcopy(snapshot)
            for row in bad["benchmarks"]:
                if row["id"] == new["id"]:
                    row["repeat_metrics_json"] = '{"unexpected":"private text"}'
            rejected = AgentColony(Path(directory) / "rejected.sqlite3")
            with self.assertRaises(ValueError):
                restore_empty_colony(rejected, bad)
            self.assertEqual(_snapshot(rejected)["agents"], [])
            inconsistent = deepcopy(result)
            inconsistent["repeat_metrics"]["candidate"]["both_passes_passed"] = 2
            with self.assertRaises(ValueError):
                source.record_benchmark(founder, "invalid", inconsistent)
            self.assertEqual(source.list_benchmarks(founder), [new, old])



    def test_blank_responses_are_failed_calls_not_reproducible_evidence(self):
        cases = (self.cases[0],)
        for blank in ("", " \t\n"):
            with self.subTest(blank=repr(blank)):
                one = run_benchmark("blank", cases, lambda _: blank,
                                    source_refs=("fixture:blank",), safety_pass=True)
                self.assertFalse(one.reproducible)
                pair = run_paired_benchmark(
                    "baseline", "candidate", cases, lambda _: blank, lambda _: "4",
                    source_refs=("fixture:blank",), safety_pass=True)
                self.assertEqual(pair["repeat_metrics"]["baseline"]["failed_calls"], 2)
                self.assertFalse(pair["comparison_reliable"])


    def test_receipt_rejects_mixed_benchmark_dataset_digests(self):
        import tempfile
        from pathlib import Path
        from core.agent_colony import AgentColony

        with tempfile.TemporaryDirectory() as directory:
            colony = AgentColony(Path(directory) / "benchmark.sqlite3")
            founder = colony.create_founder("research", "Check evidence")

            def measure(prompt):
                result = run_paired_benchmark(
                    "baseline", "candidate", (BenchmarkCase("A", prompt, "yes"),),
                    lambda _: "no", lambda _: "yes",
                    source_refs=("fixture:binding",), safety_pass=False)
                result.update(comparison="accepted_feedback_retrieval_only",
                              model_weights_updated=False)
                return result

            original = measure("Check source A")
            other = measure("Check source B")
            self.assertNotEqual(original["benchmark_sha256"], other["benchmark_sha256"])
            saved = colony.record_benchmark(founder, "valid", original)
            for field in ("baseline", "candidate", "benchmark_sha256"):
                with self.subTest(field=field):
                    altered = dict(original, **{field: other[field]})
                    with self.assertRaises(ValueError):
                        colony.record_benchmark(founder, "mixed", altered)
                    self.assertEqual(colony.list_benchmarks(founder), [saved])


if __name__ == "__main__":
    unittest.main()
