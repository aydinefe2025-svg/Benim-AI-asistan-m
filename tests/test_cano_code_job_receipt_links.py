"""Authenticated owner code-job receipts: safe CI and Render links."""
import unittest
from core.cano_development_status import render_owner_code_status, summarize_recent_code_jobs


class FakeUI:
    def __init__(self):
        self.messages = []
        self.links = []

    def info(self, message):
        self.messages.append(message)

    def link_button(self, label, url):
        self.links.append((label, url))


class CodeJobReceiptLinksTests(unittest.TestCase):
    def test_verified_deploy_shows_pr_ci_and_render_receipts(self):
        ui = FakeUI()
        render_owner_code_status(ui, [{
            "status": "deployed",
            "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/583",
            "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105",
            "deploy_id": "dep-dbuqqtrm8hqs73b5i87g",
        }])
        urls = [link for _, link in ui.links]
        self.assertIn("https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105", urls)
        self.assertIn("https://dashboard.render.com/web/srv-dbiulm8473hc73amkjtg/deploys/dep-dbuqqtrm8hqs73b5i87g", urls)

    def test_recent_valid_complete_receipt_is_not_hidden_by_newer_incomplete_row(self):
        """A stale deployed status without CI/deploy must not hide actual proof."""
        ui = FakeUI()
        render_owner_code_status(ui, [
            {"status": "deployed",
             "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/610",
             "ci_run_url": "",
             "deploy_id": ""},
            {"status": "deployed",
             "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/605",
             "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105",
             "deploy_id": "dep-dbuqqtrm8hqs73b5i87g"},
        ])
        urls = [url for _, url in ui.links]
        self.assertIn(
            "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105",
            urls)
        self.assertIn(
            "https://dashboard.render.com/web/srv-dbiulm8473hc73amkjtg/deploys/dep-dbuqqtrm8hqs73b5i87g",
            urls)

    def test_app_has_one_phone_visible_receipt_renderer_and_no_unsafe_sidebar_pr(self):
        """Owner-only receipt links must come from the validated link renderer."""
        import ast
        from pathlib import Path
        app = Path(__file__).resolve().parents[1] / "app.py"
        source = app.read_text("utf-8")
        tree = ast.parse(source)
        calls = [node for node in ast.walk(tree)
                 if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)
                 and node.func.id == "render_owner_code_status"]
        self.assertEqual(len(calls), 1)
        self.assertEqual([ast.unparse(arg) for arg in calls[0].args],
                         ["st", "_CODE_JOB_RECEIPTS"])
        self.assertIn(
            "if _OWNER_KEY and _CODE_JOB_RECEIPTS is not None:", source)
        sidebar = source.split("# Authenticated owner status", 1)[1].split(
            "# 🔒 Her sağlayıcı", 1)[0]
        self.assertNotIn('st.link_button("Geliştirme PR', sidebar)
        self.assertIn("_CODE_JOB_RECEIPTS = _code_store.recent()", sidebar)

    def test_deployed_status_without_full_receipts_does_not_count_as_proven(self):
        complete = {
            "status": "deployed",
            "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/605",
            "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105",
            "deploy_id": "dep-dbuqqtrm8hqs73b5i87g",
        }
        incomplete = {
            "status": "deployed",
            "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/610",
            "ci_run_url": "",
            "deploy_id": "",
        }
        untrusted = {
            "status": "deployed",
            "pr_url": "https://github.com/evil-org/fake/pull/3",
            "ci_run_url": complete["ci_run_url"],
            "deploy_id": complete["deploy_id"],
        }
        rows = [incomplete, untrusted, complete, {"status": "queued"},
                {"status": "blocked"}]
        stats = summarize_recent_code_jobs(rows)
        self.assertEqual(1, stats["deployed"])
        self.assertEqual(2, stats["unverified_deployments"])
        self.assertEqual(1, stats["active"])
        self.assertEqual(1, stats["blocked"])
        self.assertEqual(complete["pr_url"], stats["last_pr_url"])
        ui = FakeUI()
        render_owner_code_status(ui, rows)
        self.assertIn("1 tam makbuzlu", ui.messages[0])
        self.assertIn("2 makbuzu eksik", ui.messages[0])
        urls = [link for _, link in ui.links]
        self.assertIn(complete["pr_url"], urls)
        self.assertNotIn(incomplete["pr_url"], urls)
        self.assertNotIn(untrusted["pr_url"], urls)

    def test_partial_ci_receipt_never_becomes_a_verified_deployment(self):
        rows = [{
            "status": "deployed",
            "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/610",
            "ci_run_url": "",
            "deploy_id": "dep-dbuqqtrm8hqs73b5i87g",
        }]
        ui = FakeUI()
        stats = render_owner_code_status(ui, rows)
        self.assertEqual(0, stats["deployed"])
        self.assertEqual(1, stats["unverified_deployments"])
        self.assertEqual([], ui.links)
        self.assertIn("1 makbuzu eksik", ui.messages[0])

    def test_unsafe_urls_and_non_deployed_rows_never_render_receipt_links(self):
        ui = FakeUI()
        render_owner_code_status(ui, [
            {"status": "blocked", "pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/583",
             "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/44315632105",
             "deploy_id": "dep-dbuqqtrm8hqs73b5i87g"},
            {"status": "deployed", "pr_url": "https://github.com/evil/pull/1",
             "ci_run_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/1.evil",
             "deploy_id": "dep-1/../../evil"},
        ])
        self.assertEqual([], ui.links)

    def test_active_job_stages_are_distinguishable_without_exposing_goals(self):
        # A real running job and an existing draft currently appear under the
        # same vague "queued/running" count. Owners cannot tell whether their
        # new job has progressed to a PR or a CI receipt.
        rows = [
            {"status": "queued", "goal": "SECRET QUEUED GOAL"},
            {"status": "running", "goal": "SECRET RUNNING GOAL",
             "owner_key": "SECRET OWNER"},
            {"status": "pr_open", "pr_url":
             "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/123"},
            {"status": "ci_verified", "ci_run_url":
             "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/456"},
        ]
        ui = FakeUI()
        stats = render_owner_code_status(ui, rows)
        self.assertEqual(4, stats["active"])
        message = ui.messages[0]
        self.assertIn("1 sırada", message)
        self.assertIn("1 çalışıyor", message)
        self.assertIn("1 PR taslağı kaydı", message)
        self.assertIn("1 CI doğrulama etiketi", message)
        self.assertNotIn("SECRET", message)
        # Merely stored pr_open/ci_verified labels cannot be advertised as
        # independently verified CI, and must not expose nondeployed links.
        self.assertEqual([], ui.links)

    def test_private_goal_and_owner_are_not_shown(self):
        ui = FakeUI()
        render_owner_code_status(ui, [{"status": "deployed", "pr_url": "", "goal": "SECRET GOAL", "owner_key": "SECRET OWNER"}])
        self.assertNotIn("SECRET GOAL", str(ui.messages))
        self.assertNotIn("SECRET OWNER", str(ui.messages))


    def test_blocked_reason_summary_is_safe_bounded_and_limited_to_recent_eight(self):
        rows = [
            {"status": "blocked", "reason_code": code}
            for code in (
                "missing_safe_target",
                "unsafe_candidate",
                "model_invalid_output",
                "model_invalid_json",
                "model_invalid_edits",
                "source_or_model_unavailable",
                "private-provider-response-123",
                "unsafe_candidate",
            )
        ]
        rows.append({"status": "blocked", "reason_code": "candidate_invalid_text"})
        stats = summarize_recent_code_jobs(rows)
        reasons = stats["blocked_reason_counts"]
        self.assertLessEqual(len(reasons), 5)
        self.assertEqual(8, sum(reasons.values()))
        self.assertEqual(3, reasons["Diğer"])
        self.assertNotIn("private-provider-response-123", str(reasons))
        self.assertNotIn("candidate_invalid_text", str(reasons))
        self.assertIn("önerilen kod güvenlik denetimini geçmedi", str(reasons))

        ui = FakeUI()
        render_owner_code_status(ui, rows)
        self.assertIn("Son engel nedenleri:", ui.messages[0])
        self.assertNotIn("private-provider-response-123", ui.messages[0])


    def test_known_non_actionable_goal_is_explained_without_private_text(self):
        ui = FakeUI()
        rows = [{"status": "blocked", "reason_code": "non_actionable_goal",
                 "goal": "SECRET GOAL", "owner_key": "SECRET OWNER"}]
        stats = render_owner_code_status(ui, rows)
        self.assertEqual({"uygulanabilir bir geliştirme hedefi bulunamadı": 1},
                         stats["blocked_reason_counts"])
        self.assertIn("Neden: uygulanabilir bir geliştirme hedefi bulunamadı", ui.messages[0])
        self.assertNotIn("SECRET", ui.messages[0])
        self.assertEqual([], ui.links)


if __name__ == "__main__":
    unittest.main()
