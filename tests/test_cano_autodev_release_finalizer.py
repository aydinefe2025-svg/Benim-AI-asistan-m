import unittest
from pathlib import Path

from scripts.cano_autodev_release_finalizer import (
    REPO,
    SERVICE_ID,
    SOURCE,
    WORKFLOWS,
    validate_evidence,
    _safe_operational_error_category,
)


JOB = "3e2ec90a-a659-43dc-a73b-08429549d0ff"
BRANCH = "cano-autodev-" + JOB.replace("-", "")
HEAD = "36f79eda9105781a4f5b2bab91fdc4c21c5c27dd"
MERGE = "ae96e70d99f83c7f15239a47a42910addd6aa3ed"
LIVE = MERGE
PR_BLOB = "a" * 40
TEST_BLOB = "b" * 40


def evidence():
    pr = {
        "state": "closed",
        "merged": True,
        "number": 1210,
        "changed_files": 2,
        "html_url": f"https://github.com/{REPO}/pull/1210",
        "head": {"ref": BRANCH, "sha": HEAD,
                 "repo": {"full_name": REPO}},
        "base": {"ref": "main"},
        "merge_commit_sha": MERGE,
    }
    workflows = {
        name: {"workflow_id": workflow_id, "name": name, "id": workflow_id + 100,
               "head_sha": HEAD, "status": "completed", "conclusion": "success"}
        for workflow_id, name in WORKFLOWS.items()
    }
    service = {"id": SERVICE_ID, "branch": "main", "autoDeploy": "no"}
    deploy = {
        "id": "dep-dc7vfil9fdbs73cg04q0",
        "status": "live",
        "commit": {"id": LIVE},
        "finishedAt": "2026-12-02T10:51:09.321528Z",
    }
    ancestry = {
        "base_sha": MERGE,
        "head_sha": LIVE,
        "merge_base_sha": MERGE,
        "behind_by": 0,
        "status": "identical",
    }
    files = [
        {"filename": SOURCE, "status": "modified", "deletions": 0,
         "additions": 26, "sha": PR_BLOB},
        {"filename": "tests/test_cano_code_job_receipt_links.py",
         "status": "modified", "deletions": 0, "additions": 30,
         "sha": TEST_BLOB},
    ]
    live_files = {SOURCE: PR_BLOB,
                  "tests/test_cano_code_job_receipt_links.py": TEST_BLOB}
    return pr, workflows, service, deploy, ancestry, files, live_files


class AutodevReleaseFinalizerTests(unittest.TestCase):

    def test_network_unreachable_before_query_uses_same_role_over_neon_https(self):
        import http.client
        import json
        import os
        import sys
        import types
        from unittest.mock import MagicMock, patch
        from scripts import cano_autodev_release_finalizer as finalizer

        class OperationalError(Exception):
            pass

        env = {
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": REPO,
            "CANO_AUTODEV_JOB_ID": JOB,
            "CANO_AUTODEV_DATABASE_URL":
                "postgresql://unused:unused@ep-example.c-7.eu-central-1.aws.neon.tech/assistant_pg",
            "CANO_RELEASE_FINALIZER_EXEC": "test-only:p@ss",
        }
        response = MagicMock(status=200)
        response.read.return_value = json.dumps({"results": [
            {"rows": []}, {"rows": []}, {"rowCount": 1, "rows": [["t"]],
             "fields": [{"dataTypeID": 16}]},
        ]}).encode()
        https = MagicMock()
        https.getresponse.return_value = response
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"psycopg": types.SimpleNamespace(OperationalError=OperationalError)}
        ), patch.object(finalizer, "_connection",
                       side_effect=OperationalError("network is unreachable")), patch.object(
            http.client, "HTTPSConnection", return_value=https
        ) as client:
            try:
                finalizer.finalize()
            except OperationalError:
                self.fail("pre-query network failure must use the same-role HTTPS transport")
        client.assert_called_once_with("api.c-7.eu-central-1.aws.neon.tech", timeout=20)
        method, route = https.request.call_args.args[:2]
        self.assertEqual((method, route), ("POST", "/sql"))
        kwargs = https.request.call_args.kwargs
        self.assertIn("cano_release_finalizer_exec:test-only%3Ap%40ss@ep-example.",
                      kwargs["headers"]["Neon-Connection-String"])
        self.assertNotIn("unused", kwargs["headers"]["Neon-Connection-String"])
        queries = json.loads(kwargs["body"])["queries"]
        self.assertEqual([q["query"] for q in queries[:2]],
                         ["SET LOCAL statement_timeout = 10000",
                          "SET LOCAL lock_timeout = 3000"])
        self.assertEqual(queries[2], {
            "query": "SELECT cano_release_gate.finalize($1::uuid)", "params": [JOB],
        })
        https.close.assert_called_once()

    def test_authentication_error_does_not_switch_transport(self):
        import http.client
        import os
        import sys
        import types
        from unittest.mock import patch
        from scripts import cano_autodev_release_finalizer as finalizer

        class OperationalError(Exception):
            pass

        env = {"GITHUB_REF": "refs/heads/main",
               "GITHUB_EVENT_NAME": "workflow_dispatch",
               "GITHUB_REPOSITORY": REPO,
               "CANO_AUTODEV_JOB_ID": JOB,
               "CANO_RELEASE_FINALIZER_EXEC": "test-only"}
        with patch.dict(os.environ, env, clear=True), patch.dict(
            sys.modules, {"psycopg": types.SimpleNamespace(OperationalError=OperationalError)}
        ), patch.object(finalizer, "_connection",
                       side_effect=OperationalError("password authentication failed")), patch.object(
            http.client, "HTTPSConnection"
        ) as client:
            with self.assertRaises(OperationalError):
                finalizer.finalize()
            client.assert_not_called()

    def test_operational_errors_map_to_safe_categories_only(self):
        cases = {
            'could not translate host name "private.neon.tech"':
                "database_dns_failure",
            'connection to server at "host" timed out':
                "database_connection_timeout",
            "connection refused": "database_connection_refused",
            "SSL error: certificate verify failed": "database_tls_failure",
            "opaque provider error with sensitive details":
                "database_operational_error_unclassified",
        }
        for message, expected in cases.items():
            with self.subTest(expected=expected):
                self.assertEqual(_safe_operational_error_category(None, message), expected)
        self.assertEqual(_safe_operational_error_category("08006", "private detail"),
                         "database_connection_failed")

    def test_exact_merged_ci_live_file_evidence_produces_receipt(self):
        items = evidence()
        receipt = validate_evidence(JOB, BRANCH, *items, LIVE)
        self.assertEqual(receipt, {
            "job_id": JOB,
            "branch_name": BRANCH,
            "pr_url": f"https://github.com/{REPO}/pull/1210",
            "head_sha": HEAD,
            "ci_url": f"https://github.com/{REPO}/actions/runs/400902119",
            "deploy_id": "dep-dc7vfil9fdbs73cg04q0",
            "finished_at": "2026-12-02T10:51:09.321528Z",
        })

    def test_rejects_unmerged_or_mismatched_deploy(self):
        items = list(evidence())
        items[0] = dict(items[0], merged=False)
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE))
        items = list(evidence())
        items[3] = dict(items[3], commit={"id": "c" * 40})
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE))

    def test_rejects_failed_workflow_and_changed_live_blob(self):
        items = list(evidence())
        workflows = dict(items[1])
        failed_name = next(name for name in workflows if name != "Core tests")
        workflows[failed_name] = dict(workflows[failed_name], conclusion="failure")
        items[1] = workflows
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE))
        items = list(evidence())
        items[6] = dict(items[6], **{SOURCE: "c" * 40})
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE))

    def test_requires_exact_owner_job_branch_and_allowed_source_test_pair(self):
        items = list(evidence())
        self.assertIsNone(validate_evidence(JOB, "cano/owner-job-" + JOB, *items, LIVE))
        items = list(evidence())
        files = list(items[5])
        files[1] = dict(files[1], filename="tests/unrelated_test.py")
        items[5] = files
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE))

    def test_rejection_returns_safe_category_without_payload(self):
        items = list(evidence())
        diagnostics = []
        items[3] = dict(items[3], commit={"id": "c" * 40})
        self.assertIsNone(validate_evidence(JOB, BRANCH, *items, LIVE,
                                            diagnostics=diagnostics))
        self.assertEqual(diagnostics, ["deploy_commit_contract"])

    def test_pr_list_is_locator_only_and_full_detail_is_fetched(self):
        source = (Path(__file__).resolve().parents[1]
                  / "scripts" / "cano_autodev_release_finalizer.py").read_text()
        self.assertIn('candidate = pulls[0]', source)
        self.assertIn('pr = _gh(gh_token, f"/repos/{REPO}/pulls/{number}")', source)

    def test_sql_gate_keeps_separate_logins_owner_scope_expiry_and_no_broad_grants(self):
        sql = (Path(__file__).resolve().parents[1]
               / "scripts" / "cano_autodev_release_gate.sql").read_text().lower()
        self.assertIn("session_user <> 'cano_release_receipt_reviewer'", sql)
        self.assertIn("session_user <> 'cano_release_finalizer_exec'", sql)
        self.assertIn("owner_key = p_owner_key", sql)
        self.assertIn("p_owner_key !~ '^oidc_[0-9a-f]{64}$'", sql)
        self.assertIn("status = 'ci_verified'", sql)
        self.assertIn("status = 'deployed'", sql)
        self.assertIn("expires_at > clock_timestamp()", sql)
        self.assertIn("set consumed_at = clock_timestamp()", sql)
        self.assertIn("j.status = 'ci_verified'", sql)
        self.assertIn("a.consumed_at is not null", sql)
        self.assertIn("a.expires_at > clock_timestamp()", sql)
        self.assertIn("expires_at <= clock_timestamp()", sql)
        self.assertIn("set local role cano_release_finalizer_owner", sql)
        self.assertIn("reset role", sql)
        self.assertIn("revoke set option for cano_release_finalizer_owner", sql)
        self.assertIn("from public", sql)
        self.assertIn("to cano_release_receipt_reviewer", sql)
        self.assertIn("to cano_release_finalizer_exec", sql)
        self.assertNotIn("grant all", sql)
        self.assertNotIn("bypassrls", sql)
        self.assertNotIn("superuser", sql)


if __name__ == "__main__":
    unittest.main()
