"""Secret-free CI proof for a native worker's synthetic regression assertion.

The worker never imports or executes generated code. This isolated CI process
runs precisely one generated assertion against the parent source and then
against the proposed source. A test that already passes, errors, or fails on
the candidate is not a RED/GREEN proof.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

SOURCE = "core/cano_development_status.py"
TEST = "tests/test_cano_code_job_receipt_links.py"
BRANCH = re.compile(r"cano-autodev-([0-9a-f]{32})\Z")
METHOD = re.compile(r"test_native_autodev_[0-9a-f]{32}\Z")


class RegressionRejected(RuntimeError):
    pass


def check_regression(root: Path, name: str, baseline: bytes):
    if not METHOD.fullmatch(name):
        raise RegressionRejected("invalid_test_identity")
    source = root / SOURCE
    proposed = source.read_bytes()
    if proposed == baseline:
        raise RegressionRejected("unchanged_source")
    target = "tests.test_cano_code_job_receipt_links.CodeJobReceiptLinksTests." + name

    def run(env):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "-v", target],
            cwd=root, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30)
        return result.returncode, result.stdout + result.stderr

    # No cached candidate module may leak into the baseline execution.
    # This script must run only on an isolated, secret-free CI runner.
    with tempfile.TemporaryDirectory() as cache:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPYCACHEPREFIX=cache, PYTHONIOENCODING="utf-8")
        try:
            source.write_bytes(baseline)
            rc, output = run(env)
            if (rc != 1 or "Ran 1 test in " not in output
                    or "FAIL: " + name + " " not in output
                    or "FAILED (failures=1)" not in output):
                raise RegressionRejected("baseline_not_expected_red")
        finally:
            source.write_bytes(proposed)
        rc, output = run(env)
        if rc != 0 or "Ran 1 test in " not in output or not re.search(r"(?m)^OK\s*$", output):
            raise RegressionRejected("candidate_not_green")
    return True


def main():
    root = Path.cwd()
    match = BRANCH.fullmatch(os.getenv("CANO_NATIVE_BRANCH", ""))
    if not match:
        raise RegressionRejected("invalid_native_branch")
    name = "test_native_autodev_" + match.group(1)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, timeout=15)

    tree = ast.parse((root / TEST).read_bytes())
    methods = [m for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == "CodeJobReceiptLinksTests"
               for m in node.body if isinstance(m, ast.FunctionDef) and m.name == name]
    if not methods:
        subject = git("show", "-s", "--format=%s", "HEAD").decode("utf-8").strip()
        if subject.startswith("CANO bounded source and regression proposal "):
            raise RegressionRejected("generated_assertion_missing")
        print("CANO_NATIVE_REGRESSION=LEGACY_OR_MANUAL_NO_NATIVE_PROOF")
        return 0
    if len(methods) != 1:
        raise RegressionRejected("ambiguous_generated_assertion")
    parents = git("show", "-s", "--format=%P", "HEAD").decode("ascii").split()
    if len(parents) != 1 or not re.fullmatch(r"[0-9a-f]{40}", parents[0]):
        raise RegressionRejected("invalid_parent_commit")
    changed = git("diff", "--name-only", parents[0], "HEAD").decode("utf-8").splitlines()
    if len(changed) != 2 or set(changed) != {SOURCE, TEST}:
        raise RegressionRejected("unexpected_candidate_files")
    baseline = git("show", parents[0] + ":" + SOURCE)
    check_regression(root, name, baseline)
    print("CANO_NATIVE_REGRESSION=RED_GREEN_PASS")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RegressionRejected as exc:
        print("CANO_NATIVE_REGRESSION=" + str(exc))
        sys.exit(1)
    except Exception:
        print("CANO_NATIVE_REGRESSION=UNVERIFIABLE")
        sys.exit(1)
