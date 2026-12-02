"""Visible, owner-only CANO code receipts instead of hidden mobile sidebar."""
import unittest
from pathlib import Path
from core.cano_development_status import (
    summarize_recent_code_jobs, render_owner_code_status,
)

ROOT = Path(__file__).resolve().parents[1]
CANONICAL_PR = "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/574"


class FakeStreamlit:
    def __init__(self):
        self.messages = []
        self.links = []

    def info(self, text):
        self.messages.append(text)

    def link_button(self, label, url):
        self.links.append((label, url))


class OwnerCodeStatusTests(unittest.TestCase):
    def test_blocked_reason_uses_only_fixed_translations(self):
        for reason, label in (
            ("source_or_model_unavailable", "kaynak veya model erişilemedi"),
            ("unsafe_candidate", "önerilen kod güvenlik denetimini geçmedi"),
            ("model_invalid_json", "model yanıtı okunabilir JSON biçiminde değildi"),
            ("candidate_unsafe_operation_added", "aday güvenlik denetimini geçmedi"),
        ):
            with self.subTest(reason=reason):
                st = FakeStreamlit()
                render_owner_code_status(st, [
                    {"status": "blocked", "reason_code": reason,
                     "goal": "PRIVATE GOAL", "owner_key": "PRIVATE OWNER"},
                ])
                self.assertIn(label, st.messages[0])
                self.assertNotIn("PRIVATE", st.messages[0])
                self.assertEqual([], st.links)

        st = FakeStreamlit()
        render_owner_code_status(st, [
            {"status": "blocked", "reason_code": "SECRET UNKNOWN REASON"},
        ])
        self.assertIn("En yeni kod işi: engellendi.", st.messages[0])
        self.assertNotIn("SECRET", st.messages[0])

    def test_owner_jobs_without_ci_deploy_are_unverified_and_private(self):
        st = FakeStreamlit()
        jobs = [
            {"status": "deployed", "pr_url": CANONICAL_PR,
             "goal": "private user request", "owner_key": "secret-owner"},
            {"status": "blocked", "pr_url": ""},
            {"status": "queued", "pr_url": ""},
        ]
        result = render_owner_code_status(st, jobs)
        self.assertEqual((3, 0, 1, 1, 1), (
            result["total"], result["deployed"], result["active"],
            result["blocked"], result["unverified_deployments"]))
        visible = " ".join(st.messages)
        self.assertIn("0 tam makbuzlu", visible)
        self.assertIn("1 makbuzu eksik", visible)
        self.assertIn("1 sırada/çalışıyor", visible)
        self.assertIn("1 engellendi", visible)
        self.assertNotIn("private user request", visible)
        self.assertNotIn("secret-owner", visible)
        self.assertEqual([], st.links)

    def test_untrusted_pr_url_never_becomes_external_link(self):
        st = FakeStreamlit()
        result = render_owner_code_status(st, [
            {"status": "deployed", "pr_url":
             "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/574.evil.test"},
            {"status": "running", "pr_url": "javascript:alert(1)"},
        ])
        self.assertIsNone(result["last_pr_url"])
        self.assertEqual([], st.links)

    def test_empty_queue_is_not_reported_as_running_or_deployed(self):
        st = FakeStreamlit()
        result = render_owner_code_status(st, [])
        self.assertEqual((0, 0, 0), (
            result["deployed"], result["active"], result["blocked"]))
        self.assertIn("0 tam makbuzlu", " ".join(st.messages))

    def test_single_pass_recent_jobs_keep_visible_verified_receipt_links(self):
        """A one-pass owner-scoped result must not lose its receipt links."""
        st = FakeStreamlit()
        jobs = iter([{
            "status": "deployed",
            "pr_url": CANONICAL_PR,
            "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44717625508",
            "deploy_id": "dep-dc01u0v40ujc73f694rg",
        }])
        stats = render_owner_code_status(st, jobs)
        self.assertEqual(1, stats["deployed"])
        self.assertEqual(3, len(st.links))
        self.assertEqual(CANONICAL_PR, st.links[0][1])

    def test_newest_queued_job_is_explicitly_distinguished_from_old_deployments(self):
        st = FakeStreamlit()
        jobs = [
            {"status": "queued", "goal": "PRIVATE CURRENT GOAL", "id": "private-id"},
            {"status": "deployed", "pr_url": CANONICAL_PR,
             "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44717625508",
             "deploy_id": "dep-dc01u0v40ujc73f694rg"},
            {"status": "blocked"},
        ]
        stats = render_owner_code_status(st, jobs)
        visible = " ".join(st.messages)
        self.assertIn("En yeni kod işi: sırada", visible)
        self.assertEqual(1, len(st.messages))
        self.assertNotIn("PRIVATE CURRENT GOAL", visible)
        self.assertNotIn("private-id", visible)
        self.assertEqual(1, stats["deployed"])
        self.assertEqual(1, stats["active"])

    def test_newest_running_job_is_explicitly_distinguished(self):
        st = FakeStreamlit()
        render_owner_code_status(st, [{"status": "running"}, {"status": "deployed"}])
        self.assertIn("En yeni kod işi: çalışıyor", " ".join(st.messages))
        self.assertEqual(1, len(st.messages))

    def test_newest_pr_ci_or_blocked_job_is_distinguished_from_old_release(self):
        # The live mobile view currently distinguishes only queued/running.
        # A newer blocked job or intermediate receipt must not be obscured
        # by older successful deployment counts.
        for status, label in (
            ("pr_open", "En yeni kod işi: PR taslağı kaydı."),
            ("ci_verified", "En yeni kod işi: CI doğrulama etiketi."),
            ("blocked", "En yeni kod işi: engellendi."),
        ):
            with self.subTest(status=status):
                st = FakeStreamlit()
                stats = render_owner_code_status(st, [
                    {"status": status, "goal": "PRIVATE NEW GOAL",
                     "owner_key": "PRIVATE OWNER", "reason_code": "PRIVATE REASON"},
                    {"status": "deployed", "pr_url": CANONICAL_PR,
                     "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44717625508",
                     "deploy_id": "dep-dc01u0v40ujc73f694rg"},
                ])
                self.assertEqual(1, len(st.messages))
                self.assertTrue(st.messages[0].startswith(label))
                self.assertNotIn("PRIVATE", st.messages[0])
                self.assertEqual(1, stats["deployed"])
                self.assertEqual(3, len(st.links))

    def test_unrecognized_latest_status_is_not_echoed(self):
        st = FakeStreamlit()
        render_owner_code_status(st, [{"status": "PRIVATE UNKNOWN STATUS"}])
        self.assertEqual(1, len(st.messages))
        self.assertNotIn("PRIVATE UNKNOWN STATUS", st.messages[0])
        self.assertNotIn("En yeni kod işi:", st.messages[0])

    def test_main_mobile_view_is_owner_gated_and_not_sidebar_only(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("_CODE_JOB_RECEIPTS = None", source)
        self.assertIn("_CODE_JOB_RECEIPTS = _code_store.recent()", source)
        self.assertIn(
            "if _OWNER_KEY and _CODE_JOB_RECEIPTS is not None:\n"
            "    render_owner_code_status(st, _CODE_JOB_RECEIPTS)", source)
        self.assertLess(
            source.index("render_owner_code_status(st, _CODE_JOB_RECEIPTS)"),
            source.index('st.chat_input('),
        )

    def test_model_prompt_admits_separate_queued_code_worker(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("ayrı zamanlanmış kod işçisi", source)
        self.assertIn("güvenli PR/CI", source)


if __name__ == "__main__":
    unittest.main()
