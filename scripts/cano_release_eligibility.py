"""Read-only, fail-closed eligibility screen for bounded CANO self-release PRs.

This is only an independent static policy witness. Passing DOES NOT authorize
a merge by itself: verified owner/Neon job, exact CI head, concurrent main
SHA, GitHub protections and Render live SHA must also be checked separately.
Never check out or run candidate code with credentials here.
"""
from __future__ import annotations

import json
import os
import re
import sys
from urllib.request import Request, HTTPRedirectHandler, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

REPO = "aydinefe2025-svg/Benim-AI-asistan-m"
SOURCE = "core/cano_development_status.py"
TESTS = frozenset({
    "tests/test_cano_owner_code_progress.py",
    "tests/test_cano_code_job_receipt_links.py",
})
BRANCH = re.compile(r"(?:cano/owner-job-[0-9a-f]{8}-[a-z0-9-]{3,48}|cano-autodev-[0-9a-f]{32})\Z")
SHA = re.compile(r"[a-f0-9]{40}\Z")
# Reject new imports, execution, file/network/API access, reflection, and
# owner/private-data readers even if they are hidden in strings/comments.
DANGEROUS_ADDITION = re.compile(
    r"(?i)(?:\b(?:import|from|eval|exec|compile|open|input|globals|locals|"
    r"vars|getattr|setattr|delattr|__import__|subprocess|requests|urllib|"
    r"httpx|socket|pickle|secret|credential|password|token|def|class|lambda)\b"
    r"|\b(?:os|sys|shutil|pathlib|importlib)\s*\."
    r"|__|\b(?:st\.secrets|st\.session_state|st\.user)\b"
    r"|\bst\.(?:info|write|caption|json|markdown|text|code|link_button|"
    r"metric|dataframe|table|success|warning|error|exception)\s*\("
    r"|\b(?:print|display|logging)\s*\("
    r"|\b(?:goal|owner_key|email|identity|subject)\b)"
)


def assess(pr, files):
    """Return (eligible, allowlisted_reason). No token, user or payload logging."""
    if not isinstance(pr, dict) or not isinstance(files, list):
        return False, "malformed_input"
    head, base = pr.get("head"), pr.get("base")
    if not isinstance(head, dict) or not isinstance(base, dict):
        return False, "missing_pr_identity"
    if (pr.get("state") != "open"
            or type(pr.get("number")) is not int or pr["number"] <= 0
            or not isinstance(head.get("repo"), dict)
            or head["repo"].get("full_name") != REPO
            or not isinstance(base.get("repo"), dict)
            or base["repo"].get("full_name") != REPO
            or base.get("ref") != "main"
            or not isinstance(head.get("ref"), str)
            or not BRANCH.fullmatch(head["ref"])
            or not isinstance(head.get("sha"), str)
            or not SHA.fullmatch(head["sha"])):
        return False, "untrusted_pr_identity"
    if (type(pr.get("changed_files")) is not int
            or pr["changed_files"] != len(files)
            or not 2 <= len(files) <= 3):
        return False, "incomplete_diff"
    names = []
    for f in files:
        if not isinstance(f, dict):
            return False, "malformed_file"
        name = f.get("filename")
        if not isinstance(name, str) or name in names:
            return False, "duplicate_or_invalid_path"
        names.append(name)
        if (f.get("status") != "modified"
                or type(f.get("additions")) is not int
                or type(f.get("deletions")) is not int
                or f["additions"] < 0 or f["deletions"] < 0
                or not isinstance(f.get("patch"), str)):
            return False, "unverifiable_patch"
    name_set = set(names)
    if SOURCE not in name_set or not name_set.intersection(TESTS):
        return False, "missing_source_or_regression"
    if not name_set.issubset({SOURCE, *TESTS}):
        return False, "outside_bounded_scope"
    for f in files:
        if f["filename"] == SOURCE:
            if f["additions"] > 40 or f["deletions"] > 40:
                return False, "source_diff_too_large"
            # Removing a receipt guard can weaken owner privacy without any
            # suspicious added line. Require independent review instead.
            if f["deletions"]:
                return False, "source_deletion_requires_review"
            added = [
                line[1:] for line in f["patch"].splitlines()
                if line.startswith("+") and not line.startswith("+++")
            ]
            if any(DANGEROUS_ADDITION.search(line) for line in added):
                return False, "unsafe_source_addition"
        elif f["additions"] + f["deletions"] > 250:
            return False, "test_diff_too_large"
    return True, "bounded_diff_eligible"


def _github_json(path, token):
    if not isinstance(token, str) or not token:
        raise ValueError("read_only_token_unavailable")
    req = Request(f"https://api.github.com/repos/{REPO}/{path}", headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urlopen(req, timeout=15) as response:
        return json.load(response)


def _pr_identity(pr):
    number = pr["number"]
    if type(number) is not int or number <= 0 or pr["state"] != "open":
        raise ValueError("untrusted_pr_identity")
    refs = []
    for key in ("base", "head"):
        ref = pr[key]
        sha = ref["sha"]
        if not isinstance(sha, str) or not SHA.fullmatch(sha) or ref["repo"]["full_name"] != REPO:
            raise ValueError("untrusted_pr_identity")
        refs.append((ref["ref"], sha))
    return number, tuple(refs), pr["changed_files"]


def _github_files(pr, token):
    """Read immutable commit comparison; confirm current PR identity afterward."""
    identity = _pr_identity(pr)
    number, ((_, base_sha), (_, head_sha)), count = identity
    if type(count) is not int or not 2 <= count <= 3:
        raise ValueError("incomplete_diff")
    # The compare endpoint returns the complete changed-file listing (up to
    # 300 files) on its first page. A bounded PR must match the event count.
    comparison = _github_json(f"compare/{base_sha}...{head_sha}?per_page=1&page=1", token)
    records = comparison.get("files") if isinstance(comparison, dict) else None
    if not isinstance(records, list) or len(records) != count:
        raise ValueError("unverifiable_file_listing")
    current = _github_json(f"pulls/{number}", token)
    if _pr_identity(current) != identity:
        raise ValueError("pr_identity_changed")
    return records


def main():
    """CI runs this trusted-base script and prints only an allowlisted result."""
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as handle:
            event = json.load(handle)
        pr = event["pull_request"]
        if not isinstance(pr, dict):
            raise ValueError("missing_pr")
        files = _github_files(pr, os.environ.get("GH_TOKEN", ""))
        eligible, reason = assess(pr, files)
        # Exact commits and current PR identity were checked above. Later
        # authorization and merge still require their own current-SHA checks.
        print("CANO_RELEASE_ELIGIBILITY=" + ("PASS" if eligible else "REVIEW_REQUIRED"))
        print("CANO_RELEASE_REASON=" + reason)
        print("CANO_RELEASE_PR=" + str(pr["number"]))
        print("CANO_RELEASE_HEAD_SHA=" + str(pr["head"]["sha"])[:40])
        return 0 if eligible else 1
    except Exception:
        # Do not print exception text: upstream may include credentials.
        print("CANO_RELEASE_ELIGIBILITY=REVIEW_REQUIRED")
        print("CANO_RELEASE_REASON=unverifiable_source")
        return 1


if __name__ == "__main__":
    sys.exit(main())
