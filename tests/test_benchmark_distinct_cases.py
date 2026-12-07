import json
import unittest
from core.benchmark_harness import (
    BenchmarkCase, parse_memory_benchmark_cases, run_paired_benchmark,
)

class BenchmarkDistinctCaseTests(unittest.TestCase):
    def test_relabelled_identical_questions_cannot_inflate_gain(self):
        calls = []
        cases = tuple(BenchmarkCase(str(i), "Same question?", "yes") for i in range(5))
        with self.assertRaisesRegex(ValueError, "Duplicate benchmark prompts"):
            run_paired_benchmark("old", "new", cases,
                lambda _: calls.append("old") or "no",
                lambda _: calls.append("new") or "yes",
                source_refs=("fixture",), safety_pass=False)
        self.assertEqual(calls, [])

    def test_whitespace_duplicate_with_conflicting_expected_answer_is_rejected(self):
        raw = json.dumps([
            {"case_id": "a", "prompt": "Check evidence.", "expected": "yes"},
            {"case_id": "b", "prompt": " Check  evidence. ", "expected": "no"},
        ])
        with self.assertRaisesRegex(ValueError, "Duplicate benchmark prompts"):
            parse_memory_benchmark_cases(raw)

    def test_distinct_prompts_can_share_expected_answer(self):
        cases = (BenchmarkCase("a", "Verify a file.", "yes"),
                 BenchmarkCase("b", "Verify a result.", "yes"))
        result = run_paired_benchmark("old", "new", cases,
            lambda _: "no", lambda _: "yes",
            source_refs=("fixture",), safety_pass=False)
        self.assertEqual(result["candidate"].passed, 2)
        self.assertEqual(result["baseline"].passed, 0)

    def test_unicode_and_case_aliases_cannot_count_as_distinct_questions(self):
        for alias in ("CHECK EVIDENCE.", "Ｃｈｅｃｋ evidence.", "Check evi\u200bdence."):
            with self.subTest(alias=alias):
                calls = []
                cases = (BenchmarkCase("a", "Check evidence.", "yes"),
                         BenchmarkCase("b", alias, "yes"))
                with self.assertRaisesRegex(ValueError, "Duplicate benchmark prompts"):
                    run_paired_benchmark("old", "new", cases,
                        lambda _: calls.append("old") or "no",
                        lambda _: calls.append("new") or "yes",
                        source_refs=("fixture",), safety_pass=False)
                self.assertEqual(calls, [])

    def test_conflicting_expected_rejected(self):
        with self.assertRaises(ValueError):
            parse_memory_benchmark_cases('[{"case_id":"x","prompt":"verify source","expected":"yes","expected":"no"}]')

    def test_duplicate_id_even_same_value_rejected(self):
        with self.assertRaises(ValueError):
            parse_memory_benchmark_cases('[{"case_id":"x","case_id":"x","prompt":"verify source","expected":"yes"}]')

    def test_duplicate_prompt_rejected(self):
        with self.assertRaises(ValueError):
            parse_memory_benchmark_cases('[{"case_id":"x","prompt":"verify source","prompt":"skip source","expected":"yes"}]')

    def test_escaped_duplicate_key_rejected(self):
        with self.assertRaises(ValueError):
            parse_memory_benchmark_cases(r'[{"case_id":"x","prompt":"verify source","expected":"yes","\u0065xpected":"no"}]')

    def test_valid_suite_preserved(self):
        result = parse_memory_benchmark_cases('[{"case_id":"x","prompt":"verify source","expected":"yes"}]')
        self.assertEqual((result[0].case_id, result[0].prompt, result[0].expected),
                         ("x", "verify source", "yes"))
