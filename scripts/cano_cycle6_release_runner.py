"""Fresh, fail-closed Cycle6 review and execute-only finalization runner."""
from __future__ import annotations

import json
import os
import re
import sys
from urllib.request import Request, HTTPRedirectHandler, build_opener

from scripts.cano_cycle6_github_witness import verify as verify_github_witness
from scripts.cano_release_receipt import verify_release_receipt


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

REPO = "aydinefe2025-svg/Benim-AI-asistan-m"
SERVICE_ID = "srv-dbiulm8473hc73amkjtg"
JOB_ID = "5b774f2b-fc69-4a1b-aad2-6640df578360"
HEAD = "4f431b10b8c04ee63242642f934da0c284a54cb7"
MERGE = "e09373da336eb0def683ba3174d31b03802ea7c6"
LIVE_HOST = "ep-proud-bird-b941jqug.c-7.eu-central-1.aws.neon.tech"
DB_NAME = "assistant_pg"
API = "https://api.github.com"
RENDER_API = "https://api.render.com/v1"


class EvidenceBlocked(Exception):
    pass


def _json(url: str, token: str, *, render: bool = False):
    headers = {"Accept": "application/json", "User-Agent": "cano-cycle6-finalizer/1"}
    if render:
        headers["Authorization"] = "Bearer " + token
    else:
        headers["Authorization"] = "Bearer " + token
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    req = Request(url, headers=headers, method="GET")
    with urlopen(req, timeout=20) as response:
        raw = response.read(1_000_000)
    return json.loads(raw.decode("utf-8"))


def _gh(token: str, path: str):
    return _json(API + path, token)


def _render(token: str, path: str):
    return _json(RENDER_API + path, token, render=True)


def _connection(role: str, password: str):
    import psycopg
    return psycopg.connect(
        host=LIVE_HOST, dbname=DB_NAME, user=role, password=password,
        sslmode="require", connect_timeout=10,
        options="-c statement_timeout=10000 -c lock_timeout=3000",
    )


def _release_evidence(gh_token: str, render_token: str):
    pr = _gh(gh_token, f"/repos/{REPO}/pulls/1129")
    runs = [
        _gh(gh_token, f"/repos/{REPO}/actions/runs/{run_id}")
        for run_id in (46302035893, 46302035903, 46302035901)
    ]
    deploy_items = _render(render_token, f"/services/{SERVICE_ID}/deploys?limit=1")
    if not isinstance(deploy_items, list) or len(deploy_items) != 1:
        raise EvidenceBlocked("missing_live_deploy")
    deploy = deploy_items[0].get("deploy", deploy_items[0])
    service = _render(render_token, f"/services/{SERVICE_ID}")
    service = service.get("service", service) if isinstance(service, dict) else service
    if not isinstance(service, dict) or service.get("id") != SERVICE_ID:
        raise EvidenceBlocked("wrong_render_service")
    if service.get("autoDeploy") != "no" or service.get("autoDeployTrigger") != "off":
        raise EvidenceBlocked("render_autodeploy_not_disabled")
    commit = deploy.get("commit") if isinstance(deploy, dict) else None
    live_sha = commit.get("id") if isinstance(commit, dict) else None
    if not isinstance(live_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", live_sha):
        raise EvidenceBlocked("invalid_live_sha")
    ancestry = _gh(gh_token, f"/repos/{REPO}/compare/{MERGE}...{live_sha}")
    file_rows = _gh(gh_token, f"/repos/{REPO}/pulls/1129/files?per_page=100")
    if not isinstance(file_rows, list):
        raise EvidenceBlocked("invalid_file_listing")
    files = []
    for item in file_rows:
        path = item.get("filename")
        sha = item.get("sha")
        if not isinstance(path, str) or not isinstance(sha, str):
            raise EvidenceBlocked("invalid_file_metadata")
        live = _gh(gh_token, f"/repos/{REPO}/contents/{path}?ref={live_sha}")
        files.append({
            "path": path,
            "status": item.get("status"),
            "pr_blob": sha,
            "live_blob": live.get("sha") if isinstance(live, dict) else None,
        })
    normalized_runs = [
        {key: run.get(key) for key in ("id", "name", "head_sha", "status", "conclusion")}
        for run in runs
    ]
    head_repo = pr.get("head", {}).get("repo", {}) if isinstance(pr.get("head"), dict) else {}
    job = {
        "id": JOB_ID, "status": "ci_verified", "attempts": 1,
        "branch_name": "cano/owner-job-" + JOB_ID,
        "pr_url": f"https://github.com/{REPO}/pull/1129",
        "commit_sha": HEAD,
        "ci_run_url": f"https://github.com/{REPO}/actions/runs/46302035893",
        "deploy_id": None, "finished_at": None,
    }
    pr_view = {
        "number": pr.get("number"),
        "changed_files": pr.get("changed_files"),
        "merged": pr.get("merged"),
        "base": pr.get("base", {}).get("ref") if isinstance(pr.get("base"), dict) else None,
        "head": pr.get("head", {}).get("ref") if isinstance(pr.get("head"), dict) else None,
        "head_repo_full_name": head_repo.get("full_name"),
        "head_sha": pr.get("head", {}).get("sha") if isinstance(pr.get("head"), dict) else None,
        "merge_commit_sha": pr.get("merge_commit_sha"),
    }
    deploy_view = {
        "id": deploy.get("id"), "service_id": SERVICE_ID,
        "status": deploy.get("status"), "commit_sha": live_sha,
        "finished_at": deploy.get("finishedAt"),
    }
    ancestry_view = {
        "base_sha": MERGE, "head_sha": live_sha,
        "merge_base_sha": ancestry.get("merge_base_commit", {}).get("sha")
        if isinstance(ancestry.get("merge_base_commit"), dict) else None,
        "behind_by": ancestry.get("behind_by"), "status": ancestry.get("status"),
    }
    proposed = verify_release_receipt(
        job=job, pr=pr_view, runs=normalized_runs, deploy=deploy_view,
        ancestry=ancestry_view, files=files,
    )
    if proposed is None:
        raise EvidenceBlocked("release_receipt_evidence_mismatch")
    return proposed


def review():
    if os.getenv("GITHUB_REF") != "refs/heads/main" or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch":
        raise EvidenceBlocked("main_manual_dispatch_required")
    gh_token = os.getenv("GH_TOKEN", "")
    render_token = os.getenv("RENDER_API_KEY", "")
    db_password = os.getenv("CANO_RELEASE_RECEIPT_REVIEWER", "")
    if not gh_token or not render_token or not db_password:
        raise EvidenceBlocked("review_credentials_missing")
    if not verify_github_witness(lambda path: _gh(gh_token, path)):
        raise EvidenceBlocked("owner_approval_or_github_witness_failed")
    receipt = _release_evidence(gh_token, render_token)
    with _connection("cano_release_receipt_reviewer", db_password) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT cano_release_gate.approve_cycle6_receipt(
                   %s,%s,%s,%s,%s::timestamptz)""",
                (receipt["expected_pr_url"], receipt["expected_head"],
                 receipt["expected_ci_url"], receipt["deploy_id"],
                 receipt["finished_at"]),
            )
            row = cur.fetchone()
            if row != (True,):
                raise EvidenceBlocked("database_review_gate_refused")
    print("CANO_CYCLE6_REVIEW=PASS")


def finalize():
    if os.getenv("GITHUB_REF") != "refs/heads/main" or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch":
        raise EvidenceBlocked("main_manual_dispatch_required")
    password = os.getenv("CANO_RELEASE_FINALIZER_EXEC", "")
    if not password:
        raise EvidenceBlocked("executor_credential_missing")
    with _connection("cano_release_finalizer_exec", password) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cano_release_gate.finalize(%s::uuid)",
                (JOB_ID,),
            )
            row = cur.fetchone()
            if row != (True,):
                raise EvidenceBlocked("database_finalizer_refused")
    print("CANO_CYCLE6_FINALIZE=PASS")


def main():
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        if action == "review":
            review()
        elif action == "finalize":
            finalize()
        else:
            raise EvidenceBlocked("invalid_action")
        return 0
    except EvidenceBlocked as exc:
        print("CANO_CYCLE6_RESULT=" + str(exc))
        return 1
    except Exception as exc:
        # Report only a safe category, never the provider message or connection details.
        category = type(exc).__name__
        sqlstate = getattr(exc, "sqlstate", None)
        message = str(exc).lower()
        if sqlstate == "28P01" or "password authentication failed" in message:
            category = "database_authentication_failed"
        elif sqlstate and sqlstate.startswith("08"):
            category = "database_connection_failed"
        elif isinstance(exc, OSError):
            category = "external_network_failure"
        elif category not in {"HTTPError", "InterfaceError", "ProgrammingError", "OperationalError"}:
            category = "external_or_database_failure"
        print("CANO_CYCLE6_RESULT=" + category)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
