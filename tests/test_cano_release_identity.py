"""Release witness must bind reviewed files to the exact event commits."""
import copy
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import cano_release_eligibility as gate


class ReleaseIdentityTests(unittest.TestCase):
    def fixture(self):
        event = {"number": 711, "state": "open", "changed_files": 2,
                 "head": {"sha": "a" * 40, "ref": "cano-autodev-" + "c" * 32,
                          "repo": {"full_name": gate.REPO}},
                 "base": {"sha": "b" * 40, "ref": "main", "repo": {"full_name": gate.REPO}}}
        files = [{"filename": gate.SOURCE, "status": "modified", "additions": 1,
                  "deletions": 0, "patch": "@@ -1,0 +1 @@\n+    # bounded fixture"},
                 {"filename": sorted(gate.TESTS)[0], "status": "modified", "additions": 1,
                  "deletions": 0, "patch": "@@ -1,0 +1 @@\n+    # regression fixture"}]
        return event, files

    def run_witness(self, *, changed=None):
        event, files = self.fixture()
        current = copy.deepcopy(event)
        if changed:
            current[changed]["sha"] = "d" * 40
        calls = []
        compare_path = f"/compare/{event['base']['sha']}...{event['head']['sha']}"
        def fetch(request, *, timeout):
            url = request.full_url
            calls.append(url)
            if url.endswith("/files?per_page=100"):
                return io.BytesIO(json.dumps(files).encode())
            if compare_path in url:
                return io.BytesIO(json.dumps({"files": files}).encode())
            if url.endswith("/pulls/711"):
                return io.BytesIO(json.dumps(current).encode())
            raise AssertionError("Unexpected API URL")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "event.json"
            path.write_text(json.dumps({"pull_request": event}), encoding="utf-8")
            with patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(path), "GH_TOKEN": "fixture-only"}), \
                 patch.object(gate, "urlopen", side_effect=fetch), redirect_stdout(io.StringIO()) as out:
                code = gate.main()
        return code, out.getvalue(), calls, compare_path

    def test_exact_commits_not_mutable_file_listing(self):
        code, output, calls, compare_path = self.run_witness()
        self.assertEqual(code, 0, output)
        self.assertIn("CANO_RELEASE_ELIGIBILITY=PASS", output)
        self.assertTrue(any(compare_path in url for url in calls), calls)
        self.assertFalse(any("/files?" in url for url in calls), calls)

    def test_head_or_base_change_requires_review(self):
        for changed in ("head", "base"):
            with self.subTest(changed=changed):
                code, output, _, _ = self.run_witness(changed=changed)
                self.assertEqual(code, 1, output)
                self.assertIn("CANO_RELEASE_ELIGIBILITY=REVIEW_REQUIRED", output)
                self.assertNotIn("CANO_RELEASE_ELIGIBILITY=PASS", output)
