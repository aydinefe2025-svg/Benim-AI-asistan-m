"""Integration checks for colony feedback retrieval against a no-memory baseline."""
import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from core.agent_colony import AgentColony
from core.benchmark_harness import (
    BenchmarkCase, parse_memory_benchmark_cases, run_colony_memory_benchmark,
)
from core.colony_panel import render_colony_panel


class MemoryAwareFakeClient:
    def __init__(self):
        self.prompts = []

    def chat(self, model, system, prompt):
        self.prompts.append(prompt)
        has_approved_lesson = "Prefer primary evidence" in prompt
        question_one = "Question one" in prompt
        if has_approved_lesson:
            return "correct" if question_one else "wrong"
        return "wrong" if question_one else "correct"


class BenchmarkPanelUI:
    def __init__(self, *, run_benchmark=False):
        self.sidebar = self
        self.session_state = {}
        self.run_benchmark = run_benchmark
        self.calls = []
        self.case_json = '[{"case_id":"one","prompt":"Question about evidence","expected":"answer"}]'

    def expander(self, *args, **kwargs): return nullcontext()
    def form(self, *args, **kwargs): return nullcontext()
    def caption(self, text): self.calls.append(("caption", text))
    def info(self, text): self.calls.append(("info", text))
    def warning(self, text): self.calls.append(("warning", text))
    def error(self, text): self.calls.append(("error", text))
    def success(self, text): self.calls.append(("success", text))
    def subheader(self, text): self.calls.append(("subheader", text))
    def write(self, *args, **kwargs): pass
    def rerun(self): pass
    def selectbox(self, label, options, **kwargs): return options[0]
    def text_input(self, label, **kwargs): return "reviewed-set-v1"
    def text_area(self, label, **kwargs):
        return self.case_json if label == "İnsan tarafından etiketlenmiş testler (JSON)" else ""
    def checkbox(self, label, **kwargs): return False
    def file_uploader(self, *args, **kwargs): return None
    def button(self, *args, **kwargs): return False
    def form_submit_button(self, label, **kwargs):
        if label == "Ders açık/kapalı karşılaştırmasını başlat" and self.run_benchmark:
            self.run_benchmark = False
            return True
        return False
    def download_button(self, *args, **kwargs): return None


class ColonyMemoryBenchmarkTests(unittest.TestCase):
    def test_panel_explains_prerequisite_when_no_accepted_lessons_exist(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            colony.create_founder("researcher", "Be precise.")
            ui = BenchmarkPanelUI(run_benchmark=True)
            provider_prompts = []
            with patch("core.colony_panel._session_database_path", return_value=path):
                render_colony_panel(
                    ui, answer=lambda prompt: provider_prompts.append(prompt) or "answer")
            self.assertEqual(provider_prompts, [])
            self.assertNotIn("cano_memory_benchmark", ui.session_state)
            self.assertTrue(any(
                "en az bir dersi kabul edip kaydedin" in message
                for kind, message in ui.calls if kind == "info"))

    def test_panel_makes_no_provider_calls_until_user_starts_paired_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            agent = colony.create_founder("researcher", "Be precise.")
            colony.feedback(agent, "Question about evidence", "Prefer primary evidence",
                            "review:case-1", accepted=True)

            for submit, expected_calls in ((False, 0), (True, 4)):
                ui = BenchmarkPanelUI(run_benchmark=submit)
                provider_prompts = []
                def provider(prompt):
                    provider_prompts.append(prompt)
                    return "answer"
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=provider)
                self.assertEqual(len(provider_prompts), expected_calls)
                self.assertEqual(
                    "cano_memory_benchmark" in ui.session_state, submit)
                if submit:
                    self.assertEqual(len(provider_prompts), 4)
                    self.assertTrue(all("Prefer primary evidence" not in prompt
                                        for prompt in provider_prompts[::2]))
                    self.assertTrue(all("Prefer primary evidence" in prompt
                                        for prompt in provider_prompts[1::2]))

    def test_panel_exposes_repeat_results_and_warns_on_unstable_gain(self):
        class RecordingUI(BenchmarkPanelUI):
            def write(self, *args, **kwargs):
                self.calls.append(("write", " ".join(map(str, args))))

            def download_button(self, *args, **kwargs):
                self.calls.append(("download", kwargs["data"]))

        for stable in (True, False):
            with self.subTest(stable=stable), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "colony.sqlite3"
                colony = AgentColony(path)
                agent = colony.create_founder("researcher", "Verify evidence")
                colony.feedback(agent, "*", "Prefer primary evidence",
                                "review:fixture", accepted=True)
                ui = RecordingUI(run_benchmark=True)
                ui.case_json = json.dumps([{"case_id": "one", "prompt": "private question",
                                           "expected": "private reference answer"}])
                calls = []
                outputs = iter(["miss", "private reference answer", "miss",
                                "private reference answer" if stable else "other"])
                def answer(prompt):
                    calls.append(prompt)
                    return next(outputs)
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=answer)
                self.assertEqual(len(calls), 4)
                self.assertTrue(any("İki denemede de" in message
                                    for kind, message in ui.calls if kind == "write"))
                self.assertEqual(any("Güvenilir iyileşme kanıtı değil" in message
                                     for kind, message in ui.calls if kind == "warning"),
                                 not stable)
                report = json.loads(next(message for kind, message in ui.calls
                                         if kind == "download"))
                self.assertEqual(report["repeat_delta"], 1.0 if stable else 0.0)
                self.assertIs(report["comparison_reliable"], stable)
                self.assertEqual(report["repeat_metrics"]["candidate"]["both_passes_passed"],
                                 int(stable))
                self.assertNotIn("private question", repr(report))
                self.assertNotIn("private reference answer", repr(report))

    def test_explicit_local_profile_is_used_only_for_submitted_measurement(self):
        class LocalUI(BenchmarkPanelUI):
            def checkbox(self, label, **kwargs):
                return kwargs.get("key") == "cano_memory_cold_profile"
        class LocalClient:
            def __init__(self): self.calls = []
            def chat(self, model, system, prompt):
                self.calls.append(model)
                return "answer"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            agent = colony.create_founder("researcher", "Be precise.")
            colony.feedback(agent, "Question about evidence", "Prefer primary evidence",
                            "review:case-1", accepted=True)
            for submit, expected in ((False, 0), (True, 4)):
                ui = LocalUI(run_benchmark=submit)
                client = LocalClient()
                normal = []
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=lambda p: normal.append(p) or "answer",
                                        local_benchmark_route=(client, "qwen3:8b"))
                self.assertEqual(client.calls, ["qwen3:8b"] * expected)
                self.assertEqual(normal, [])
                if submit:
                    self.assertEqual(ui.session_state["cano_memory_benchmark"]["measurement_profile"],
                                     "local-cold-load")

    def test_explicit_feedback_withdrawal_preserves_original_record(self):
        class WithdrawUI(BenchmarkPanelUI):
            def __init__(self, confirmed):
                super().__init__()
                self.confirmed = confirmed
            def checkbox(self, label, **kwargs):
                return self.confirmed if kwargs.get("key", "").startswith("cano_feedback_withdraw_confirm_") else False
            def form_submit_button(self, label, **kwargs):
                return label == "Dersi yeniden incelemeye al"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            agent = colony.create_founder("researcher", "Be precise.")
            feedback_id = colony.feedback(agent, "*", "Check primary evidence", "fixture:review", accepted=True)
            provider_calls = []
            for confirmed in (False, True):
                ui = WithdrawUI(confirmed)
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=lambda p: provider_calls.append(p) or "answer")
                self.assertEqual(len(colony.list_accepted_feedback(agent)), int(not confirmed))
            self.assertEqual(provider_calls, [])
            with colony._db() as db:
                saved = dict(db.execute("SELECT * FROM colony_feedback WHERE id=?", (feedback_id,)).fetchone())
            self.assertEqual(saved["evidence"], "fixture:review")
            self.assertEqual(saved["accepted"], 0)

    def test_withdrawal_selection_shows_evidence_before_record_bound_confirmation(self):
        from contextlib import contextmanager

        class WithdrawSelectionUI(BenchmarkPanelUI):
            def __init__(self, record):
                super().__init__()
                self.record = record
                self.events = []
                self.in_form = False

            @contextmanager
            def form(self, key, **kwargs):
                self.events.append(("form", key))
                self.in_form = True
                try:
                    yield
                finally:
                    self.in_form = False

            def selectbox(self, label, options, **kwargs):
                if label == "Geri çekilecek ders":
                    self.events.append(("select", self.in_form))
                    return self.record
                return super().selectbox(label, options, **kwargs)

            def write(self, *args, **kwargs):
                self.events.append(("write", args))

            def checkbox(self, label, **kwargs):
                if label == "Bu dersi etkin hafızadan çıkarmayı onaylıyorum":
                    self.events.append(("confirm", kwargs["key"]))
                return False

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            agent = colony.create_founder("researcher", "Verify evidence.")
            first = colony.feedback(agent, "weather", "Check weather instruments",
                                    "fixture:one", accepted=True)
            second = colony.feedback(agent, "calibration", "Verify calibration logs",
                                     "fixture:two", accepted=True)
            keys = []
            provider_calls = []
            for record, evidence in ((first, "fixture:one"), (second, "fixture:two")):
                ui = WithdrawSelectionUI(record)
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=lambda p: provider_calls.append(p) or "answer")
                event = ("write", ("Kanıt:", evidence))
                self.assertIn(event, ui.events)
                self.assertIn(("select", False), ui.events)
                keys.append(next(value for kind, value in ui.events if kind == "confirm"))
                form_index = next(i for i, (kind, value) in enumerate(ui.events)
                                  if kind == "form" and value.startswith("cano_feedback_withdraw_"))
                self.assertLess(ui.events.index(event), form_index)
            self.assertNotEqual(keys[0], keys[1])
            self.assertEqual({r["id"] for r in colony.list_accepted_feedback(agent)},
                             {first, second})
            self.assertEqual(provider_calls, [])

    def test_durable_review_panel_requires_confirmation_and_preserves_evidence(self):
        class ReviewUI(BenchmarkPanelUI):
            def __init__(self, confirmed):
                super().__init__()
                self.confirmed = confirmed
                self.displayed = []
            def checkbox(self, label, **kwargs):
                return self.confirmed if kwargs.get("key", "").startswith("cano_pending_approve_confirm_") else False
            def form_submit_button(self, label, **kwargs):
                return label == "İncelenen dersi etkinleştir"
            def write(self, *args, **kwargs):
                self.displayed.append(args)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            agent = colony.create_founder("researcher", "Be precise.")
            item = colony.feedback(agent, "*", "Check primary evidence", "fixture:review", accepted=True)
            colony.withdraw_feedback(agent, item, approved=True)
            provider_calls = []
            for confirmed in (False, True):
                ui = ReviewUI(confirmed)
                with patch("core.colony_panel._session_database_path", return_value=path):
                    render_colony_panel(ui, answer=lambda p: provider_calls.append(p) or "answer")
                self.assertIn(("Kanıt:", "fixture:review"), ui.displayed)
                self.assertEqual(len(colony.list_accepted_feedback(agent)), int(confirmed))
            self.assertEqual(provider_calls, [])
            self.assertEqual(colony.list_pending_feedback(agent), [])
            self.assertEqual(colony.list_accepted_feedback(agent)[0]["id"], item)

    def test_ui_case_parser_bounds_and_normalizes_human_labeled_cases(self):
        cases = parse_memory_benchmark_cases(
            '[{"case_id":" case-1 ","prompt":" Question? ","expected":" Answer "}]')
        self.assertEqual(cases, (BenchmarkCase("case-1", "Question?", "Answer"),))
        for invalid in (
            "not json",
            '[]',
            '[{"case_id":"x","prompt":"p","expected":"e","unsafe":"x"}]',
            '[{"case_id":"x","prompt":"p"}]',
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_memory_benchmark_cases(invalid)

    def test_ui_case_parser_rejects_duplicate_ids_and_more_than_five_cases(self):
        duplicate = (
            '[{"case_id":"same","prompt":"p1","expected":"e"},'
            '{"case_id":"same","prompt":"p2","expected":"e"}]')
        with self.assertRaisesRegex(ValueError, "tekrarlanmamalı"):
            parse_memory_benchmark_cases(duplicate)
        too_many = [
            {"case_id": str(i), "prompt": f"p{i}", "expected": "e"}
            for i in range(6)
        ]
        with self.assertRaisesRegex(ValueError, "1 ile 5"):
            parse_memory_benchmark_cases(json.dumps(too_many))

    def test_uses_accepted_lessons_and_reports_per_case_regression_without_text(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            agent = colony.create_founder("researcher", "Be precise.")
            colony.feedback(agent, "old", "Unreviewed guess", "evidence:rejected",
                            accepted=False)
            colony.feedback(agent, "Question one", "Prefer primary evidence for Question one",
                            "evidence:approved-1", accepted=True)
            client = MemoryAwareFakeClient()
            cases = (
                BenchmarkCase("case-1", "Question one", "correct"),
                BenchmarkCase("case-2", "Question two", "correct"),
            )

            result = run_colony_memory_benchmark(
                colony, agent, cases, client=client, model="local-test",
                source_refs=("fixture:paired-memory",), safety_pass=True,
            )

            self.assertEqual(result["baseline"].passed, 1)
            self.assertEqual(result["candidate"].passed, 2)
            self.assertEqual(result["delta"], 0.5)
            self.assertEqual(result["improved_case_ids"], ["case-1"])
            self.assertEqual(result["regressed_case_ids"], [])
            self.assertEqual(result["memory_lessons_available"], 1)
            self.assertEqual(result["comparison"], "accepted_feedback_retrieval_only")
            self.assertFalse(result["model_weights_updated"])
            self.assertTrue(all("Prefer primary evidence" not in prompt
                                for prompt in client.prompts[::2]))
            self.assertTrue(any("Prefer primary evidence" in prompt
                                for prompt in client.prompts[1::2]))
            self.assertTrue(all("Unreviewed guess" not in prompt
                                for prompt in client.prompts))
            self.assertNotIn("Question one", repr(result))
            self.assertNotIn("correct", repr(result))

    def test_rejects_oversized_suite_before_any_model_call(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            agent = colony.create_founder("researcher", "Be precise.")
            client = MemoryAwareFakeClient()
            cases = tuple(BenchmarkCase(f"case-{i}", f"Question {i}", "ok")
                          for i in range(11))

            with self.assertRaisesRegex(ValueError, "40 model calls"):
                run_colony_memory_benchmark(
                    colony, agent, cases, client=client, model="local-test",
                    source_refs=("fixture:bounded",),
                )

            self.assertEqual(client.prompts, [])

    def test_agent_run_can_disable_memory_without_changing_persisted_lessons(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            agent = colony.create_founder("researcher", "Be precise.")
            colony.feedback(agent, "old", "Use accepted evidence",
                            "evidence:1", accepted=True)
            client = MemoryAwareFakeClient()

            baseline = colony.run(
                agent, "Question one", client=client, model="local-test",
                include_lessons=False,
            )

            self.assertEqual(baseline["lessons_used"], 0)
            self.assertEqual(len(colony.lessons(agent)), 1)
            with self.assertRaises(ValueError):
                colony.run(agent, "Question", client=client, model="local-test",
                           include_lessons="yes")


if __name__ == "__main__":
    unittest.main()


