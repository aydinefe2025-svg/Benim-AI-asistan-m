"""CANO scheduled draft-PR worker safety and lifecycle contracts."""
import unittest

from scripts.cano_autodev_worker import (
    extract_target, validate_candidate, process_job, Job, CandidateRejected,
)


SOURCE = "def greeting():\n    return 'old'\n"
REWRITE = "def greeting():\n    return 'new'\n"


class FakeDatabase:
    def __init__(self):
        self.completed = []
        self.blocked = []

    def record_pr(self, job_id, branch, pr_url, commit):
        self.completed.append((job_id, branch, pr_url, commit))

    def block(self, job_id, reason):
        self.blocked.append((job_id, reason))


class FakeGitHub:
    def __init__(self):
        self.calls = []

    def fetch(self, path):
        self.calls.append(("fetch", path))
        return SOURCE, "source-sha"

    def dispatch_core_ci(self, branch):
        self.calls.append(("ci", branch))

    def create_draft(self, job_id, path, source_sha, candidate, goal):
        self.calls.append(("draft", path, candidate))
        return "cano-autodev-" + job_id, "https://github.com/test/pr/3", "commitsha"


class FakeModel:
    def __init__(self, response=REWRITE):
        self.response = response
        self.calls = []

    def rewrite(self, goal, path, source):
        self.calls.append((goal, path))
        return self.response


class WorkerTests(unittest.TestCase):
    def test_goal_requires_explicit_bounded_core_python_path(self):
        self.assertEqual(
            extract_target("Fix core/cano_development_status.py count"),
            "core/cano_development_status.py",
        )
        for goal in (
            "Improve CANO automatically", "Edit ../core/status.py",
            "Edit .github/workflows/bot.yml", "Edit core/auth_login.py",
            "Edit tests/test_x.py", "Edit core/foo.py/../safe.py",
        ):
            with self.subTest(goal=goal):
                self.assertIsNone(extract_target(goal))

    def test_canonical_self_development_goal_has_bounded_real_target(self):
        from core.cano_solution_dispatch import SELF_DEVELOPMENT_GOAL
        from core.cano_code_jobs import _CYCLE_SUFFIX
        expected = "core/cano_development_status.py"
        self.assertEqual(extract_target(SELF_DEVELOPMENT_GOAL), expected)
        self.assertEqual(
            extract_target(SELF_DEVELOPMENT_GOAL + "\nDöngü 2" + _CYCLE_SUFFIX),
            expected,
        )
        # A lookalike or a generic unscoped request must never gain
        # automatic access to a code file.
        for invalid in (
            "Improve CANO automatically",
            SELF_DEVELOPMENT_GOAL + " edit core/auth_login.py",
            SELF_DEVELOPMENT_GOAL + "\nDöngü 0" + _CYCLE_SUFFIX,
            SELF_DEVELOPMENT_GOAL + "\nDöngü 2" + _CYCLE_SUFFIX + "!",
        ):
            with self.subTest(invalid=invalid[-80:]):
                self.assertIsNone(extract_target(invalid))

    def test_canonical_self_development_job_creates_only_bounded_draft(self):
        from core.cano_solution_dispatch import SELF_DEVELOPMENT_GOAL
        source_path = "core/cano_development_status.py"
        original = '_BLOCKED_REASON_LABELS = {\n    "missing_safe_target": "eksik",\n}\n'
        proposed = original.replace('    "missing_safe_target"',
                                   '    "non_actionable_goal": "uygulanabilir hedef yok",\n    "missing_safe_target"')
        tests = ('import unittest\n'
                 'from core.cano_development_status import summarize_recent_code_jobs\n'
                 'class CodeJobReceiptLinksTests(unittest.TestCase):\n'
                 '    def test_existing(self):\n        self.assertEqual(1, 1)\n'
                 '\n\nif __name__ == "__main__":\n    unittest.main()\n')
        class Github(FakeGitHub):
            def fetch(self, path):
                self.calls.append(("fetch", path))
                return (original, "a" * 40) if path == source_path else (tests, "b" * 40)
            def create_draft_pair(self, job_id, source_sha, source, test_sha, regression):
                self.calls.append(("pair", source, regression))
                return "cano-autodev-" + job_id, "https://github.com/test/pr/3", "c" * 40
        github = Github()
        store = FakeDatabase()
        model = FakeModel(proposed)
        model.regression_case = lambda *args: {
            "rows": [{"status": "blocked", "reason_code": "non_actionable_goal"}],
            "field": "blocked_reason_counts", "expected": {"uygulanabilir hedef yok": 1}}
        status = process_job(
            Job("00000000-0000-0000-0000-000000000001", SELF_DEVELOPMENT_GOAL),
            store, github, model,
        )
        self.assertEqual(status, "pr_open")
        self.assertIn(("fetch", "core/cano_development_status.py"), github.calls)
        self.assertEqual(model.calls[0][1], "core/cano_development_status.py")
        self.assertEqual(len(store.completed), 1)
        self.assertEqual(store.blocked, [])


    def test_native_cycle_pairs_source_with_declarative_regression_in_one_draft(self):
        from core.cano_solution_dispatch import SELF_DEVELOPMENT_GOAL
        uid = "12345678-1234-4123-8123-123456789abc"
        source_path = "core/cano_development_status.py"
        test_path = "tests/test_cano_code_job_receipt_links.py"
        original = '_BLOCKED_REASON_LABELS = {\n    "missing_safe_target": "eksik",\n}\n'
        proposed = original.replace('    "missing_safe_target"', '    "non_actionable_goal": "uygulanabilir hedef yok",\n    "missing_safe_target"')
        tests = ('import unittest\n'
                 'from core.cano_development_status import summarize_recent_code_jobs\n'
                 'class CodeJobReceiptLinksTests(unittest.TestCase):\n'
                 '    def test_existing(self):\n        self.assertEqual(1, 1)\n'
                 '\n\nif __name__ == "__main__":\n    unittest.main()\n')
        class Github(FakeGitHub):
            def fetch(self, path):
                self.calls.append(("fetch", path))
                return (original, "a" * 40) if path == source_path else (tests, "b" * 40)
            def create_draft_pair(self, job_id, source_sha, source, test_sha, regression):
                self.calls.append(("pair", job_id, source_sha, source, test_sha, regression))
                return "cano-autodev-" + uid.replace("-", ""), "https://github.com/test/pr/3", "c" * 40
        class Model(FakeModel):
            def regression_case(self, goal, path, original, candidate):
                return {"rows": [{"status": "blocked", "reason_code": "non_actionable_goal"}],
                        "field": "blocked_reason_counts", "expected": {"uygulanabilir hedef yok": 1}}
        gh, db, model = Github(), FakeDatabase(), Model(proposed)
        self.assertEqual("pr_open", process_job(Job(uid, SELF_DEVELOPMENT_GOAL), db, gh, model))
        pairs = [call for call in gh.calls if call[0] == "pair"]
        self.assertEqual(1, len(pairs))
        self.assertEqual((uid, "a" * 40, proposed, "b" * 40), pairs[0][1:5])
        regression = pairs[0][5]
        self.assertIn("test_native_autodev_" + uid.replace("-", ""), regression)
        self.assertIn("summarize_recent_code_jobs", regression)
        self.assertIn("uygulanabilir hedef yok", regression)
        self.assertIn("def test_existing(self):", regression)
        self.assertFalse(any(call[0] == "draft" for call in gh.calls))
        self.assertEqual(1, len(db.completed))
        self.assertEqual([], db.blocked)
        # A malicious or structurally invalid case must not reach either write.
        model.regression_case = lambda *args: {"rows": [{"status": "blocked", "goal": "private"}],
                                               "field": "blocked", "expected": 1}
        gh, db = Github(), FakeDatabase()
        self.assertEqual("blocked", process_job(Job(uid, SELF_DEVELOPMENT_GOAL), db, gh, model))
        self.assertFalse(any(call[0] in ("draft", "pair") for call in gh.calls))
        self.assertEqual([], db.completed)



    def test_native_pair_uses_one_complete_commit_and_checks_both_base_blobs(self):
        from scripts.cano_autodev_worker import GitHubDrafts, NATIVE_SOURCE, NATIVE_TEST, REPOSITORY
        uid = "12345678-1234-4123-8123-123456789abc"
        branch = "cano-autodev-" + uid.replace("-", "")
        main, source, test, tree, commit = (x * 40 for x in "abcde")
        for changed in (False, True):
            gh = GitHubDrafts.__new__(GitHubDrafts)
            calls = []
            def request(method, route, **kwargs):
                calls.append((method, route, kwargs))
                if route == "/git/ref/heads/main":
                    return {"object": {"sha": main}}
                if route == "/contents/" + NATIVE_SOURCE:
                    self.assertEqual(main, kwargs["params"]["ref"])
                    return {"type": "file", "sha": source}
                if route == "/contents/" + NATIVE_TEST:
                    self.assertEqual(main, kwargs["params"]["ref"])
                    return {"type": "file", "sha": "f"*40 if changed else test}
                if route == "/git/commits/" + main:
                    return {"tree": {"sha": "f"*40}}
                if route == "/git/trees":
                    self.assertEqual([NATIVE_SOURCE, NATIVE_TEST],
                                     [x["path"] for x in kwargs["json"]["tree"]])
                    return {"sha": tree}
                if route == "/git/commits":
                    self.assertEqual([main], kwargs["json"]["parents"])
                    self.assertEqual(tree, kwargs["json"]["tree"])
                    return {"sha": commit, "tree": {"sha": tree}, "parents": [{"sha": main}]}
                if route == "/git/refs":
                    self.assertEqual({"ref": "refs/heads/" + branch, "sha": commit}, kwargs["json"])
                    return {"ref": "refs/heads/" + branch, "object": {"sha": commit}}
                if route == "/pulls":
                    return {"state": "open", "draft": True,
                            "html_url": "https://github.com/" + REPOSITORY + "/pull/9",
                            "head": {"sha": commit, "ref": branch, "repo": {"full_name": REPOSITORY}},
                            "base": {"ref": "main"}}
                self.fail("Unexpected API route")
            gh._request = request
            if changed:
                with self.assertRaisesRegex(ValueError, "Base blob changed"):
                    gh.create_draft_pair(uid, source, "source", test, "regression")
                self.assertFalse(any(method == "POST" for method, _, _ in calls))
            else:
                self.assertEqual(commit, gh.create_draft_pair(uid, source, "source", test, "regression")[2])
                self.assertEqual(["/git/trees", "/git/commits", "/git/refs", "/pulls"],
                                 [route for method, route, _ in calls if method == "POST"])


    def test_safe_syntax_correct_fix_is_accepted(self):
        self.assertEqual(validate_candidate(SOURCE, REWRITE), REWRITE)

    def test_dangerous_or_unreviewable_change_fails_closed(self):
        invalid = (
            SOURCE,
            "def greeting(:\n    pass\n",
            "import os\n" + REWRITE,
            "def greeting():\n    return eval('1+2')\n",
            "def greeting():\n    return open('/tmp/x').read()\n",
            "def greeting():\n    return 'x'\n" * 300,
        )
        for candidate in invalid:
            with self.subTest(candidate=candidate[:30]), self.assertRaises(ValueError):
                validate_candidate(SOURCE, candidate)

    def test_one_job_creates_a_draft_only_and_records_receipt(self):
        db, github, model = FakeDatabase(), FakeGitHub(), FakeModel()
        job = Job("12345678", "Fix core/cano_development_status.py greeting")
        outcome = process_job(job, db, github, model)
        self.assertEqual(outcome, "pr_open")
        self.assertEqual(db.completed[0][1], "cano-autodev-12345678")
        self.assertEqual(len([x for x in github.calls if x[0] == "draft"]), 1)
        self.assertFalse(db.blocked)

    def test_missing_path_blocks_without_model_or_github_calls(self):
        db, github, model = FakeDatabase(), FakeGitHub(), FakeModel()
        outcome = process_job(Job("job1", "Please improve all code"), db, github, model)
        self.assertEqual(outcome, "blocked")
        self.assertEqual(db.blocked, [("job1", "missing_safe_target")])
        self.assertFalse(github.calls)
        self.assertFalse(model.calls)

    def test_model_parser_failure_is_classified_without_persisting_output(self):
        from types import SimpleNamespace
        from scripts.cano_autodev_worker import GroqRewriteModel

        model = GroqRewriteModel.__new__(GroqRewriteModel)
        model.model = "fixture"
        model.client = SimpleNamespace(chat=SimpleNamespace(
            completions=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(
                    content='{"edits": "PRIVATE_MODEL_TEXT"',
                ))],
            )),
        ))
        with self.assertRaises(CandidateRejected) as raised:
            model.rewrite("safe goal", "core/example.py", SOURCE)
        self.assertEqual(raised.exception.code, "model_invalid_json")
        self.assertNotIn("PRIVATE_MODEL_TEXT", str(raised.exception))

    def test_provider_value_error_is_not_mislabeled_as_unsafe_candidate(self):
        class FailingModel:
            def rewrite(self, goal, path, source):
                raise ValueError("PRIVATE_PROVIDER_DETAILS")

        db, github = FakeDatabase(), FakeGitHub()
        outcome = process_job(
            Job("job-private", "Fix core/example.py"),
            db, github, FailingModel(),
        )
        self.assertEqual(outcome, "blocked")
        self.assertEqual(db.blocked, [
            ("job-private", "source_or_model_unavailable"),
        ])
        self.assertNotIn("PRIVATE_PROVIDER_DETAILS", repr(db.blocked))
        self.assertFalse(any(call[0] == "draft" for call in github.calls))

    def test_invalid_generated_code_never_reaches_github_write(self):
        db, github, model = FakeDatabase(), FakeGitHub(), FakeModel(
            "import subprocess\n" + REWRITE)
        outcome = process_job(Job("job2", "Fix core/cano_development_status.py"), db, github, model)
        self.assertEqual(outcome, "blocked")
        self.assertEqual(db.blocked, [("job2", "candidate_imports_changed")])
        self.assertFalse(any(x[0] == "draft" for x in github.calls))


class FakePGCursor:
    def __init__(self, row=None):
        self.row = row
        self.queries = []
        self.rowcount = 1

    def __enter__(self): return self
    def __exit__(self, *_): return False
    def execute(self, sql, params=None): self.queries.append((sql, params))
    def fetchone(self): return self.row


class FakePGConnection:
    def __init__(self, cursor): self.cursor_value = cursor
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def cursor(self): return self.cursor_value


class IntegrationBoundaryTests(unittest.TestCase):
    def test_claim_is_one_atomic_non_retrying_locked_job(self):
        from scripts.cano_autodev_worker import NeonJobStore
        cursor = FakePGCursor(("example-id", "Fix core/cano_development_status.py"))
        store = NeonJobStore.__new__(NeonJobStore)
        store._connect = lambda: FakePGConnection(cursor)
        store.owner_key = "oidc_" + "a"*64
        job = store.claim_one()
        self.assertEqual(job.id, "example-id")
        self.assertEqual(len(cursor.queries), 2)
        self.assertIn("pg_advisory_xact_lock", cursor.queries[0][0])
        self.assertEqual(cursor.queries[0][1], ("cano-code:" + store.owner_key,))
        statement = cursor.queries[1][0]
        self.assertIn("NOT EXISTS", statement)
        self.assertIn("active.status IN ('running','pr_open','ci_verified')", statement)
        self.assertIn("FOR UPDATE SKIP LOCKED", statement)
        self.assertIn("attempts=0", statement)
        self.assertIn("LIMIT 1", statement)
        self.assertIn("RETURNING j.id::text,j.goal", statement)
        self.assertIn("owner_key=%s", statement)

    def test_blocked_reason_persistence_allows_only_fixed_candidate_codes(self):
        from scripts.cano_autodev_worker import (
            CANDIDATE_REJECTION_CODES, NeonJobStore,
        )
        for code in CANDIDATE_REJECTION_CODES:
            with self.subTest(code=code):
                cursor = FakePGCursor()
                store = NeonJobStore.__new__(NeonJobStore)
                store._connect = lambda: FakePGConnection(cursor)
                store.owner_key = "oidc_" + "a" * 64
                store.block("00000000-0000-0000-0000-000000000001", code)
                self.assertEqual(len(cursor.queries), 1)
                self.assertEqual(cursor.queries[0][1][0], code)

        cursor = FakePGCursor()
        store = NeonJobStore.__new__(NeonJobStore)
        store._connect = lambda: FakePGConnection(cursor)
        store.owner_key = "oidc_" + "a" * 64
        with self.assertRaisesRegex(ValueError, "^Unapproved reason code$"):
            store.block(
                "00000000-0000-0000-0000-000000000001",
                "PRIVATE_UNKNOWN_REASON",
            )
        self.assertEqual(cursor.queries, [])

    def test_draft_pr_never_includes_private_goal_text(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        request_log = []
        api = GitHubDrafts.__new__(GitHubDrafts)

        def request(method, path, **options):
            request_log.append((method, path, options))
            if path.endswith("/git/ref/heads/main"):
                return {"object": {"sha": "mainsha"}}
            if path.endswith("/contents/core/safe.py"):
                return {"commit": {"sha": "a" * 40}}
            if path.endswith("/pulls"):
                return {
                    "state": "open", "draft": True,
                    "html_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7",
                    "head": {
                        "ref": "cano-autodev-12345678123441238123123456789abc",
                        "sha": "a" * 40,
                        "repo": {"full_name": "aydinefe2025-svg/Benim-AI-asistan-m"},
                    },
                    "base": {"ref": "main"},
                }
            return {}
        api._request = request
        uid = "12345678-1234-4123-8123-123456789abc"
        private_goal = "Fix core/safe.py; confidential meeting identifier 24680"
        branch, url, sha = api.create_draft(
            uid, "core/safe.py", "blobsha", REWRITE, private_goal)
        self.assertEqual(sha, "a" * 40)
        self.assertEqual(
            url, "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7")
        self.assertTrue(branch.startswith("cano-autodev-"))
        pull = request_log[-1][2]["json"]
        self.assertTrue(pull["draft"])
        self.assertNotIn("24680", pull["body"])
        self.assertNotIn("24680", pull["title"])

    def test_github_draft_receipt_rejects_wrong_branch_sha_repo_or_state(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        uid = "12345678-1234-4123-8123-123456789abc"
        branch = "cano-autodev-" + uid.replace("-", "")
        correct = {
            "state": "open", "draft": True,
            "html_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7",
            "head": {
                "ref": branch, "sha": "a" * 40,
                "repo": {"full_name": "aydinefe2025-svg/Benim-AI-asistan-m"},
            },
            "base": {"ref": "main"},
        }
        corrupt = {
            "merged_or_closed": dict(correct, state="closed"),
            "not_draft": dict(correct, draft=False),
            "different_branch": dict(correct, head=dict(correct["head"], ref="other")),
            "different_commit": dict(correct, head=dict(correct["head"], sha="b" * 40)),
            "different_repository": dict(correct, head=dict(
                correct["head"], repo={"full_name": "attacker/repo"})),
            "different_base": dict(correct, base={"ref": "not-main"}),
            "wrong_url": dict(correct, html_url="https://example.invalid/pull/7"),
            "missing_head": dict(correct, head=None),
        }
        for name, response in corrupt.items():
            with self.subTest(name=name):
                api = GitHubDrafts.__new__(GitHubDrafts)
                def request(method, path, **options):
                    if path.endswith("/git/ref/heads/main"):
                        return {"object": {"sha": "c" * 40}}
                    if path.endswith("/contents/core/safe.py"):
                        return {"commit": {"sha": "a" * 40}}
                    if path.endswith("/pulls"):
                        return response
                    return {}
                api._request = request
                with self.assertRaisesRegex(ValueError, "Unverified draft PR receipt"):
                    api.create_draft(uid, "core/safe.py", "blobsha", REWRITE,
                                     "Fix core/safe.py without secrets")

    def test_invalid_created_draft_never_records_success_or_dispatches_ci(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        api = GitHubDrafts.__new__(GitHubDrafts)
        uid = "12345678-1234-4123-8123-123456789abc"
        api.fetch = lambda path: (SOURCE, "blobsha")
        api.dispatch_core_ci = lambda branch: self.fail("must not dispatch")
        def request(method, path, **options):
            if path.endswith("/git/ref/heads/main"):
                return {"object": {"sha": "c" * 40}}
            if path.endswith("/contents/core/cano_development_status.py"):
                return {"commit": {"sha": "a" * 40}}
            if path.endswith("/pulls"):
                return {
                    "state": "open", "draft": False,
                    "html_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7",
                }
            return {}
        api._request = request
        store = FakeDatabase()
        result = process_job(
            Job(uid, "Fix core/cano_development_status.py summary"),
            store, api, FakeModel(),
        )
        self.assertEqual(result, "recovery_requires_reconcile")
        self.assertEqual(store.completed, [])
        self.assertEqual(store.blocked, [])

    def test_existing_ci_run_does_not_claim_a_second_owner_job(self):
        """One scheduled invocation must not consume another queued job
        while an older draft is still waiting on its real Core CI run.
        """
        from unittest.mock import Mock, patch
        from scripts import cano_autodev_worker as worker

        db = Mock()
        db.stale_running_one.return_value = None
        db.unverified_pr_one.return_value = worker.OpenCIReceipt(
            "00000000-0000-4000-8000-000000000001",
            "cano-autodev-" + "a" * 32,
            "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/1",
            "a" * 40,
        )
        # The defect previously called claim_one() and returned success
        # even though an earlier draft for the same owner occupied this run.
        db.claim_one.return_value = None
        values = {
            "CANO_AUTODEV_ENABLED": "true",
            "CANO_AUTODEV_DATABASE_URL": "postgresql://example.invalid/db",
            "CANO_AUTODEV_OWNER_KEY": "oidc_" + "a" * 64,
            "GROQ_API_KEY": "test-only",
            "GH_TOKEN": "test-only",
            "CANO_AUTODEV_MODEL": "test-model",
        }
        with (patch.dict("os.environ", values, clear=True),
              patch.object(worker, "NeonJobStore", return_value=db),
              patch.object(worker, "GitHubDrafts", return_value=Mock()),
              patch.object(worker, "recover_ci_dispatch",
                           return_value="ci_already_started")):
            self.assertEqual(worker.main(), 0)
        db.claim_one.assert_not_called()

    def test_disabled_worker_does_not_touch_database_or_model(self):
        from scripts.cano_autodev_worker import main
        from unittest.mock import patch
        with patch.dict("os.environ", {"CANO_AUTODEV_ENABLED": "false"}):
            self.assertEqual(main(), 0)



class WorkerURIContractTests(unittest.TestCase):
    """Use the real libpq conninfo parser; forbid any connection."""
    def test_worker_uri_preflight(self):
        from unittest.mock import patch
        from scripts.cano_autodev_worker import NeonJobStore, _safe_worker_error_category
        owner = "oidc_" + "a" * 64
        cases = (
            ("postgresql://synthetic_admin:fake@example.invalid/assistant_pg", PermissionError, "worker_uri_role_mismatch"),
            ("postgresql://cano_autodev_worker:fake@example.invalid/assistant_pg?user=synthetic_admin", PermissionError, "worker_uri_role_mismatch"),
            ("postgresql://example.invalid/assistant_pg", PermissionError, "worker_uri_role_mismatch"),
            ("postgresql://cano_autodev_worker:fake@example.invalid/other", PermissionError, "worker_uri_database_mismatch"),
            ("postgresql://cano_autodev_worker:fake@example.invalid/assistant_pg?dbname=other", PermissionError, "worker_uri_database_mismatch"),
            ("postgresql://cano_autodev_worker:fake@example.invalid", PermissionError, "worker_uri_database_mismatch"),
            ("postgresql://cano_autodev_worker:fake@example.invalid/assistant_pg?invalid_option=synthetic", ValueError, "worker_uri_parse_invalid"),
        )
        with patch("psycopg.connect", side_effect=AssertionError("network forbidden")) as connect:
            for uri, error, label in cases:
                with self.subTest(label=label):
                    with self.assertRaisesRegex(error, "^" + label + "$") as caught:
                        NeonJobStore(uri, owner)
                    self.assertEqual(_safe_worker_error_category(caught.exception), label)
            for uri in (
                "postgresql://cano_autodev_worker:fake@example.invalid/assistant_pg?sslmode=require",
                "postgres://cano_autodev_worker:fake@example.invalid/assistant_pg",
            ):
                NeonJobStore(uri, owner)
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class OwnerIsolationAndCITests(unittest.TestCase):
    """Regression cases for the second, independently-reviewed worker gate."""

    def test_owner_scope_is_mandatory_for_claim_and_transitions(self):
        from scripts.cano_autodev_worker import NeonJobStore
        owner = "oidc_" + "a" * 64
        cursor = FakePGCursor(("example-id", "Fix core/cano_development_status.py"))
        store = NeonJobStore.__new__(NeonJobStore)
        store.owner_key = owner
        store._connect = lambda: FakePGConnection(cursor)
        store.claim_one()
        self.assertIn("pg_advisory_xact_lock", cursor.queries[0][0])
        self.assertEqual(cursor.queries[0][1], ("cano-code:" + owner,))
        self.assertIn("owner_key=%s", cursor.queries[1][0])
        self.assertEqual(cursor.queries[1][1], (owner, owner, owner))
        cursor.queries.clear()
        store.record_pr("example-id", "branch", "https://github.com/example/pr/3", "sha")
        self.assertIn("owner_key=%s", cursor.queries[0][0])
        self.assertIn(owner, cursor.queries[0][1])
        cursor.queries.clear()
        store.block("example-id", "unsafe_candidate")
        self.assertIn("owner_key=%s", cursor.queries[0][0])
        self.assertIn(owner, cursor.queries[0][1])

    def test_invalid_owner_key_is_rejected_before_connecting(self):
        from scripts.cano_autodev_worker import NeonJobStore
        with self.assertRaises(PermissionError):
            NeonJobStore("postgresql://example.invalid/db", "oidc_wrong")

    def test_missing_owner_key_fails_closed_in_main(self):
        from scripts.cano_autodev_worker import main
        from unittest.mock import patch
        with patch.dict("os.environ", {
            "CANO_AUTODEV_ENABLED": "true", "CANO_AUTODEV_DATABASE_URL": "postgresql://example.invalid/db",
            "GROQ_API_KEY": "dummy", "GH_TOKEN": "dummy", "CANO_AUTODEV_MODEL": "dummy",
        }, clear=True):
            self.assertEqual(main(), 1)

    def test_pr_open_dispatches_core_ci_explicitly(self):
        db, github, model = FakeDatabase(), FakeGitHub(), FakeModel()
        github.dispatched = []
        github.dispatch_core_ci = github.dispatched.append
        result = process_job(Job("12345678", "Fix core/cano_development_status.py"), db, github, model)
        self.assertEqual(result, "pr_open")
        self.assertEqual(github.dispatched, [db.completed[0][1]])

    def test_ci_dispatch_failure_never_erases_existing_pr_receipt(self):
        db, github, model = FakeDatabase(), FakeGitHub(), FakeModel()
        def fail_dispatch(branch):
            raise RuntimeError("provider response must not be logged")
        github.dispatch_core_ci = fail_dispatch
        result = process_job(Job("12345678", "Fix core/cano_development_status.py"), db, github, model)
        self.assertEqual(result, "pr_open_ci_dispatch_failed")
        self.assertEqual(len(db.completed), 1)
        self.assertEqual(db.blocked, [])

    def test_github_accepts_empty_204_dispatch_response(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        api = GitHubDrafts.__new__(GitHubDrafts)
        class FakeResponse:
            content = b""
            def raise_for_status(self): pass
            def json(self): raise AssertionError("No JSON to parse for HTTP 204")
        class FakeSession:
            def request(self, method, url, **kwargs):
                return FakeResponse()
        api._session = FakeSession()
        api._base = "https://api.github.com/repos/aydinefe2025-svg/Benim-AI-asistan-m"
        self.assertEqual(api.dispatch_core_ci("cano-autodev-" + "a"*32), None)



class WorkerCredentialGuardTests(unittest.TestCase):
    """Administrative Neon credentials must never run the unattended code worker."""

    def store(self, role_row, rls_row=(True, False), *, inherited_memberships=0):
        from scripts.cano_autodev_worker import NeonJobStore
        class GuardCursor(FakePGCursor):
            def fetchone(self):
                sql = self.queries[-1][0]
                if 'has_column_privilege' in sql:
                    return (False, ['attempts', 'branch_name', 'commit_sha', 'finished_at', 'pr_url', 'reason_code', 'started_at', 'status', 'updated_at'])
                if 'FROM pg_auth_members' in sql:
                    return (inherited_memberships > 0,)
                if 'FROM pg_roles' in sql:
                    return role_row
                if 'FROM pg_class' in sql:
                    return rls_row
                return super().fetchone()
            def fetchall(self):
                if 'FROM pg_policies' not in self.queries[-1][0]:
                    raise AssertionError('Unexpected catalog query')
                owner = 'oidc_' + 'a'*64
                scope = "(owner_key = '" + owner + "'::text)"
                return [
                    ("cano_autodev_worker_select", "SELECT", ["cano_autodev_worker"],
                     "PERMISSIVE", scope, None),
                    ("cano_autodev_worker_update", "UPDATE", ["cano_autodev_worker"],
                     "PERMISSIVE",
                     "(" + scope + " AND (status = ANY (ARRAY['queued'::text, 'running'::text])))",
                     "(" + scope + " AND (status = ANY (ARRAY['running'::text, 'pr_open'::text, 'blocked'::text])))"),
                ]
        cur = GuardCursor()
        store = NeonJobStore.__new__(NeonJobStore)
        store.owner_key = 'oidc_' + 'a'*64
        store._connect = lambda: FakePGConnection(cur)
        return store, cur

    def test_reject_admin_and_any_unexpected_worker_role(self):
        for roles in [
            ('assistant_owner', True, False),
            ('agent_task_app', False, False),
            ('cano_autodev_worker', True, False),
            ('cano_autodev_worker', False, True),
            None,
        ]:
            with self.subTest(role=roles), self.assertRaises(PermissionError):
                store, _ = self.store(roles)
                try:
                    store.verify_worker_role()
                finally:
                    self.assertEqual(store.diagnostic_stage, "identity_contract")

    def test_reject_worker_inheriting_any_other_role_before_claim(self):
        # rolbypassrls=false is NOT sufficient. Role membership could give
        # SET ROLE access to a privileged owner or other unintended policies.
        store, cursor = self.store(
            ('cano_autodev_worker', False, False), inherited_memberships=1)
        with self.assertRaisesRegex(PermissionError, "membership"):
            store.verify_worker_role()
        self.assertFalse(any(
            'UPDATE public.cano_code_jobs' in sql
            for sql, _ in cursor.queries
        ))

    def test_reject_worker_if_table_rls_is_disabled(self):
        store, _ = self.store(('cano_autodev_worker', False, False), (False, False))
        with self.assertRaises(PermissionError):
            store.verify_worker_role()

    def test_accepts_only_rls_enforced_worker_and_queries_metadata(self):
        store, cur = self.store(('cano_autodev_worker', False, False), (True, False))
        store.verify_worker_role()
        self.assertEqual(len(cur.queries), 5)
        self.assertIn('FROM pg_roles', cur.queries[0][0])
        self.assertIn('FROM pg_auth_members', cur.queries[1][0])
        self.assertIn('FROM pg_class', cur.queries[2][0])
        self.assertIn('FROM pg_policies', cur.queries[3][0])
        self.assertIn('has_column_privilege', cur.queries[4][0])



class InterruptedDraftRecoveryTests(unittest.TestCase):
    """A created GitHub PR must not disappear from the Neon acceptance trail."""

    def test_failed_receipt_write_does_not_mark_a_real_pr_as_blocked(self):
        class BrokenReceipt(FakeDatabase):
            def record_pr(self, job_id, branch, pr_url, commit):
                raise RuntimeError("db temporarily unavailable")
        db, github = BrokenReceipt(), FakeGitHub()
        outcome = process_job(
            Job("12345678", "Fix core/cano_development_status.py count"),
            db, github, FakeModel())
        self.assertEqual(outcome, "pr_receipt_needs_reconcile")
        self.assertEqual(db.blocked, [])
        self.assertEqual(len([x for x in github.calls if x[0] == "draft"]), 1)

    def test_stale_running_job_is_owner_scoped_and_never_reclaimed_for_reexecution(self):
        from scripts.cano_autodev_worker import NeonJobStore
        cursor = FakePGCursor(("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py"))
        store = NeonJobStore.__new__(NeonJobStore)
        store.owner_key = "oidc_" + "a" * 64
        store._connect = lambda: FakePGConnection(cursor)
        job = store.stale_running_one()
        self.assertEqual(job.id, "12345678-1234-4123-8123-123456789abc")
        statement, args = cursor.queries[0]
        self.assertIn("owner_key=%s", statement)
        self.assertIn("attempts=1", statement)
        self.assertIn("pr_url IS NULL", statement)
        self.assertIn("FOR UPDATE SKIP LOCKED", statement)
        self.assertEqual(args, (store.owner_key,))

    def test_verified_existing_draft_restores_receipt_without_any_model_call(self):
        from scripts.cano_autodev_worker import reconcile_job
        job = Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py")
        db, github = FakeDatabase(), FakeGitHub()
        branch = "cano-autodev-" + job.id.replace("-", "")
        github.find_existing_draft = lambda job_id: (branch, "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/999", "a"*40)
        result = reconcile_job(job, db, github)
        self.assertEqual(result, "pr_open")
        self.assertEqual(len(db.completed), 1)
        self.assertEqual(db.completed[0][1], branch)
        self.assertEqual(len([x for x in github.calls if x[0] == "ci"]), 1)

    def test_missing_draft_never_reexecutes_or_blocks_stale_job(self):
        from scripts.cano_autodev_worker import reconcile_job
        db, github = FakeDatabase(), FakeGitHub()
        github.find_existing_draft = lambda job_id: None
        # Existing GitHub branch without a PR must never be discarded.
        github.branch_exists = lambda job_id: True
        result = reconcile_job(Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py"), db, github)
        self.assertEqual(result, "recovery_requires_reconcile")
        self.assertFalse(db.completed)
        self.assertFalse(db.blocked)
        self.assertEqual(github.calls, [])

    def test_existing_draft_must_match_repository_branch_base_and_open_draft(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        api = GitHubDrafts.__new__(GitHubDrafts)
        job_id = "12345678-1234-4123-8123-123456789abc"
        branch = "cano-autodev-" + job_id.replace("-", "")
        valid = {
            "state": "open", "draft": True,
            "html_url": "https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/999",
            "head": {"ref": branch, "sha": "a"*40,
                     "repo": {"full_name": "aydinefe2025-svg/Benim-AI-asistan-m"}},
            "base": {"ref": "main"},
        }
        api._request = lambda method, path, **options: [valid]
        self.assertEqual(api.find_existing_draft(job_id), (branch, valid["html_url"], "a"*40))
        for edit in (
            {"draft": False},
            {"base": {"ref": "dev"}},
            {"head": {"ref": "other", "sha": "a"*40, "repo": {"full_name": "aydinefe2025-svg/Benim-AI-asistan-m"}}},
            {"html_url": "https://attacker.invalid/pull/999"},
        ):
            bad = dict(valid, **edit)
            api._request = lambda method, path, **options: [bad]
            self.assertIsNone(api.find_existing_draft(job_id))



class StaleUnwrittenJobRecoveryTests(unittest.TestCase):
    """An interrupted no-branch job must not starve later owner tasks."""

    def test_old_job_without_github_branch_is_blocked_without_replay(self):
        from scripts.cano_autodev_worker import reconcile_job
        job = Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py")
        db, github = FakeDatabase(), FakeGitHub()
        github.find_existing_draft = lambda job_id: None
        github.branch_exists = lambda job_id: False
        result = reconcile_job(job, db, github)
        self.assertEqual(result, "stale_without_branch_blocked")
        self.assertEqual(db.blocked, [(job.id, "interrupted_no_github_branch")])
        self.assertFalse(db.completed)
        self.assertFalse(github.calls)

    def test_existing_branch_without_pr_is_never_discarded(self):
        from scripts.cano_autodev_worker import reconcile_job
        job = Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py")
        db, github = FakeDatabase(), FakeGitHub()
        github.find_existing_draft = lambda job_id: None
        github.branch_exists = lambda job_id: True
        self.assertEqual(reconcile_job(job, db, github), "recovery_requires_reconcile")
        self.assertEqual(db.blocked, [])

    def test_failed_github_branch_lookup_fails_closed(self):
        from scripts.cano_autodev_worker import reconcile_job
        db, github = FakeDatabase(), FakeGitHub()
        github.find_existing_draft = lambda job_id: None
        github.branch_exists = lambda job_id: (_ for _ in ()).throw(
            RuntimeError("GitHub not reachable"))
        self.assertEqual(reconcile_job(
            Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py"),
            db, github), "recovery_unavailable")
        self.assertEqual(db.blocked, [])

    def test_github_only_404_confirms_absent_branch(self):
        from scripts.cano_autodev_worker import GitHubDrafts
        api = GitHubDrafts.__new__(GitHubDrafts)
        uid = "12345678-1234-4123-8123-123456789abc"
        class FakeHTTPError(Exception):
            def __init__(self, code):
                self.response = type("Response", (), {"status_code": code})()
        branch = "cano-autodev-" + uid.replace("-", "")
        def missing_branch(method, route, **kwargs):
            if route.startswith("/git/ref/heads/"):
                raise FakeHTTPError(404)
            if route == "/pulls":
                return []
            raise AssertionError("Unexpected GitHub API path")
        api._request = missing_branch
        self.assertIs(api.branch_exists(uid), False)
        def old_pr_still_exists(method, route, **kwargs):
            if route.startswith("/git/ref/heads/"):
                raise FakeHTTPError(404)
            if route == "/pulls":
                return [{"state": "closed", "head": {"ref": branch}}]
            raise AssertionError("Unexpected GitHub API path")
        api._request = old_pr_still_exists
        self.assertIs(api.branch_exists(uid), True)
        api._request = lambda *args, **kwargs: (_ for _ in ()).throw(FakeHTTPError(403))
        with self.assertRaises(FakeHTTPError):
            api.branch_exists(uid)
        api._request = lambda *args, **kwargs: {"ref": "refs/heads/" + branch}
        self.assertIs(api.branch_exists(uid), True)
        api._request = lambda *args, **kwargs: {"ref": "refs/heads/someone-else"}
        with self.assertRaises(ValueError):
            api.branch_exists(uid)

    def test_after_verified_no_branch_stale_is_blocked_next_queued_job_may_run(self):
        from scripts.cano_autodev_worker import main
        from unittest.mock import patch, MagicMock
        old = Job("12345678-1234-4123-8123-123456789abc", "Fix core/safe.py")
        new = Job("87654321-1234-4123-8123-123456789abc", "Fix core/next.py")
        db = MagicMock()
        db.stale_running_one.return_value = old
        db.unverified_pr_one.return_value = None  # no existing PR needs CI recovery
        db.claim_one.return_value = new
        with patch.dict("os.environ", {
            "CANO_AUTODEV_ENABLED": "true",
            "CANO_AUTODEV_DATABASE_URL": "postgresql://example.invalid/db",
            "GROQ_API_KEY": "placeholder", "GH_TOKEN": "placeholder",
            "CANO_AUTODEV_MODEL": "placeholder",
            "CANO_AUTODEV_OWNER_KEY": "oidc_" + "a" * 64
        }, clear=True), patch("scripts.cano_autodev_worker.NeonJobStore", return_value=db), \
             patch("scripts.cano_autodev_worker.GitHubDrafts"), \
             patch("scripts.cano_autodev_worker.GroqRewriteModel"), \
             patch("scripts.cano_autodev_worker.reconcile_job",
                   return_value="stale_without_branch_blocked"), \
             patch("scripts.cano_autodev_worker.process_job", return_value="pr_open") as process:
            self.assertEqual(main(), 0)
            db.claim_one.assert_called_once_with()
            process.assert_called_once()
            self.assertEqual(process.call_args.args[0], new)


class SanitizedWorkerErrorCategoryTests(unittest.TestCase):
    def test_connection_failures_map_to_fixed_categories(self):
        from scripts.cano_autodev_worker import _safe_worker_error_category
        cases = [
            ("password authentication failed for user secret-name", "authentication_rejected"),
            ("could not translate host name hidden.example", "dns_resolution"),
            ("SSL certificate verify failed for hidden.example", "tls_error"),
            ("connection to hidden.example timed out", "network_timeout"),
            ("connection refused at hidden.example", "connection_refused"),
            ("no route to host hidden.example", "network_unreachable"),
            ("server closed the connection unexpectedly", "connection_lost"),
        ]
        for message, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(_safe_worker_error_category(RuntimeError(message)), expected)
                self.assertNotIn(message, _safe_worker_error_category(RuntimeError(message)))

    def test_unknown_error_returns_fixed_label_without_echoing_message(self):
        from scripts.cano_autodev_worker import _safe_worker_error_category
        secret_like = "owner-key oidc_private-value"
        self.assertEqual(
            _safe_worker_error_category(RuntimeError(secret_like)),
            "unclassified",
        )


class SanitizedConfigurationGateTests(unittest.TestCase):
    def test_valid_configuration_has_no_issues(self):
        from scripts.cano_autodev_worker import _configuration_issues
        self.assertEqual(_configuration_issues(
            "oidc_" + "a" * 64, "postgresql://redacted", "hidden",
            "token", "model"), ())

    def test_invalid_configuration_returns_fixed_labels_only(self):
        from scripts.cano_autodev_worker import _configuration_issues
        result = _configuration_issues(
            "private-owner-value", "redacted-host/path", "", "token", "")
        self.assertEqual(result, (
            "owner_key_format", "database_url_scheme",
            "groq_key_missing", "model_missing",
        ))
        self.assertNotIn("private-owner-value", repr(result))
        self.assertNotIn("redacted-host", repr(result))


class ReadOnlyPreflightTests(unittest.TestCase):
    def test_fetch_and_model_are_distinguished_without_leaking_errors(self):
        from scripts.cano_autodev_worker import _probe_source_and_model, SELF_DEVELOPMENT_GOAL
        source = FakeGitHub()
        model = FakeModel()
        self.assertEqual(_probe_source_and_model(source, model, SELF_DEVELOPMENT_GOAL),
                         "source_and_model_ok")
        self.assertEqual(source.calls, [("fetch", "core/cano_development_status.py")])
        self.assertEqual(len(model.calls), 1)

        class BrokenSource:
            def fetch(self, path):
                raise RuntimeError("private-token-string")
        self.assertEqual(_probe_source_and_model(BrokenSource(), model, SELF_DEVELOPMENT_GOAL),
                         "source_fetch_failed")

        class ModelError(Exception):
            status_code = 401
        class BrokenModel:
            def rewrite(self, *args):
                raise ModelError("private-token-string")
        self.assertEqual(_probe_source_and_model(FakeGitHub(), BrokenModel(),
                                                  SELF_DEVELOPMENT_GOAL),
                         "model_auth_rejected")

    def test_preflight_uses_same_candidate_gate_without_writes(self):
        from scripts.cano_autodev_worker import _probe_source_and_model, SELF_DEVELOPMENT_GOAL
        for candidate, expected in (
            (REWRITE, "source_and_model_ok"),
            (SOURCE, "candidate_no_change"),
            ("import os\n" + REWRITE, "candidate_imports_changed"),
            ("def greeting(:\n    pass\n", "candidate_invalid_python"),
            ("def greeting():\n    return eval('1+2')\n", "candidate_unsafe_operation_added"),
            (None, "candidate_invalid_text"),
        ):
            with self.subTest(expected=expected):
                gh = FakeGitHub()
                self.assertEqual(_probe_source_and_model(
                    gh, FakeModel(candidate), SELF_DEVELOPMENT_GOAL), expected)
                self.assertEqual(gh.calls, [("fetch", "core/cano_development_status.py")])

    def test_preflight_never_claims_or_writes(self):
        from scripts.cano_autodev_worker import main
        from unittest.mock import patch, MagicMock
        db = MagicMock()
        gh = FakeGitHub()
        model = FakeModel()
        with patch.dict("os.environ", {
            "CANO_AUTODEV_ENABLED": "true",
            "CANO_AUTODEV_DIAGNOSTIC_ONLY": "true",
            "CANO_AUTODEV_DATABASE_URL": "postgresql://example.invalid/db",
            "GROQ_API_KEY": "placeholder", "GH_TOKEN": "placeholder",
            "CANO_AUTODEV_MODEL": "placeholder",
            "CANO_AUTODEV_OWNER_KEY": "oidc_" + "a" * 64,
        }, clear=True), patch("scripts.cano_autodev_worker.NeonJobStore",
                              return_value=db), patch("scripts.cano_autodev_worker.GitHubDrafts",
                                                      return_value=gh), patch(
                 "scripts.cano_autodev_worker.GroqRewriteModel", return_value=model):
            self.assertEqual(main(), 0)
        db.claim_one.assert_not_called()
        db.stale_running_one.assert_not_called()
        db.unverified_pr_one.assert_not_called()
        self.assertEqual(gh.calls, [("fetch", "core/cano_development_status.py")])
