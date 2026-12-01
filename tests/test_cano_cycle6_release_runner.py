import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from scripts import cano_cycle6_release_runner as runner


class FakeCursor:
    def __init__(self):
        self.sql = None
        self.params = None
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql, params=None):
        self.sql, self.params = sql, params
    def fetchone(self):
        return (True,)


class FakeConnection:
    def __init__(self):
        self.cur = FakeCursor()
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def cursor(self):
        return self.cur


class Cycle6ReleaseRunnerTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GH_TOKEN": "synthetic-read-token",
            "RENDER_API_KEY": "synthetic-render-token",
            "CANO_RELEASE_RECEIPT_REVIEWER": "synthetic-review-password",
            "CANO_RELEASE_FINALIZER_EXEC": "synthetic-exec-password",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_review_requires_fresh_verified_evidence_then_calls_only_review_gate(self):
        receipt = {
            "expected_pr_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/1129",
            "expected_head": "4f431b10b8c04ee63242642f934da0c284a54cb7",
            "expected_ci_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/46302035893",
            "deploy_id": "dep-abcdefghijkl",
            "finished_at": "2026-12-01T00:00:00Z",
        }
        connection = FakeConnection()
        with patch.object(runner, "verify_github_witness", return_value=True) as witness, \
             patch.object(runner, "_release_evidence", return_value=receipt) as evidence, \
             patch.object(runner, "_connection", return_value=connection) as connect:
            out = StringIO()
            with redirect_stdout(out):
                runner.review()
        witness.assert_called_once()
        evidence.assert_called_once()
        connect.assert_called_once_with("cano_release_receipt_reviewer", "synthetic-review-password")
        self.assertIn("approve_cycle6_receipt", connection.cur.sql)
        self.assertEqual(connection.cur.params, (
            receipt["expected_pr_url"], receipt["expected_head"],
            receipt["expected_ci_url"], receipt["deploy_id"], receipt["finished_at"],
        ))
        self.assertIn("CANO_CYCLE6_REVIEW=PASS", out.getvalue())

    def test_finalizer_uses_only_executor_login_and_fixed_job(self):
        connection = FakeConnection()
        with patch.object(runner, "_connection", return_value=connection) as connect:
            out = StringIO()
            with redirect_stdout(out):
                runner.finalize()
        connect.assert_called_once_with("cano_release_finalizer_exec", "synthetic-exec-password")
        self.assertIn("cano_release_gate.finalize", connection.cur.sql)
        self.assertEqual(connection.cur.params, (runner.JOB_ID,))
        self.assertIn("CANO_CYCLE6_FINALIZE=PASS", out.getvalue())

    def test_non_main_dispatch_fails_closed(self):
        with patch.dict(os.environ, {"GITHUB_REF": "refs/heads/fix/test"}):
            with self.assertRaises(runner.EvidenceBlocked):
                runner.finalize()


if __name__ == "__main__":
    unittest.main()
