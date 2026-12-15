"""Two-person, exact-evidence finalizer for CANO autodev receipts.

This is a manually dispatched, trusted-main workflow. It never runs candidate
code. Review validates GitHub, CI, Render, and live file evidence before
issuing a short-lived database approval; a separate execute-only login consumes
that approval.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from uuid import UUID


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

REPO = "aydinefe2025-svg/Benim-AI-asistan-m"
SERVICE_ID = "srv-dbiulm8473hc73amkjtg"
API = "https://api.github.com"
RENDER_API = "https://api.render.com/v1"
WORKFLOWS = {
    400902019: "Core tests",
    404495512: "Public research checks",
    425333337: "CANO bounded self-release eligibility (read-only)",
}
SOURCE = "core/cano_development_status.py"
TESTS = frozenset({
    "tests/test_cano_owner_code_progress.py",
    "tests/test_cano_code_job_receipt_links.py",
})
SHA = re.compile(r"[a-f0-9]{40}\Z")
JOB_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")


class EvidenceBlocked(Exception):
    pass


def _json(url: str, token: str, *, render: bool = False):
    headers = {"Accept": "application/json", "User-Agent": "cano-autodev-finalizer/1"}
    headers["Authorization"] = "Bearer " + token
    if not render:
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    req = Request(url, headers=headers, method="GET")
    with urlopen(req, timeout=20) as response:
        raw = response.read(1_000_000)
    return json.loads(raw.decode("utf-8"))


def _gh(token: str, path: str):
    return _json(API + path, token)


def _render(token: str, path: str):
    return _json(RENDER_API + path, token, render=True)


def validate_evidence(job_id, branch, pr, workflows, service, deploy,
                      ancestry, files, live_files, main_sha, diagnostics=None):
    """Return a compact receipt only when every provider witness agrees."""
    def reject(reason):
        if diagnostics is not None:
            diagnostics.append(reason)
        return None
    if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
        return reject("invalid_job_id")
    expected_branch = "cano-autodev-" + job_id.replace("-", "")
    if branch != expected_branch:
        return reject("branch_mismatch")
    if not isinstance(pr, dict) or not isinstance(service, dict):
        return reject("pr_or_service_shape")
    head = pr.get("head")
    base = pr.get("base")
    if not isinstance(head, dict) or not isinstance(base, dict):
        return reject("head_or_base_shape")
    head_repo = head.get("repo")
    if not isinstance(head_repo, dict):
        return reject("head_repo_shape")
    head_sha = head.get("sha")
    merge_sha = pr.get("merge_commit_sha")
    pr_url = pr.get("html_url")
    if (pr.get("state") != "closed" or pr.get("merged") is not True
            or pr.get("base", {}).get("ref") != "main"
            or head.get("ref") != expected_branch
            or head_repo.get("full_name") != REPO
            or type(pr.get("number")) is not int or pr["number"] <= 0
            or not isinstance(head_sha, str) or not SHA.fullmatch(head_sha)
            or not isinstance(merge_sha, str) or not SHA.fullmatch(merge_sha)
            or not isinstance(pr_url, str)
            or not re.fullmatch(
                rf"https://github[.]com/{re.escape(REPO)}/pull/[1-9][0-9]*", pr_url)):
        return reject("merged_pr_contract")
    if (pr.get("changed_files") != len(files) or len(files) != 2
            or not isinstance(files, list) or not isinstance(live_files, dict)):
        return reject("file_count_contract")
    rows = {}
    for item in files:
        if not isinstance(item, dict):
            return reject("file_record_shape")
        path = item.get("filename")
        if (not isinstance(path, str) or path in rows
                or item.get("status") != "modified"
                or type(item.get("deletions")) is not int
                or item["deletions"] != 0
                or type(item.get("additions")) is not int
                or not isinstance(item.get("sha"), str)
                or not SHA.fullmatch(item["sha"])):
            return reject("file_metadata_contract")
        if ((path == SOURCE and item["additions"] > 40)
                or (path != SOURCE and item["additions"] + item["deletions"] > 250)):
            return reject("file_size_contract")
        rows[path] = item
    if SOURCE not in rows or len(set(rows).intersection(TESTS)) != 1:
        return reject("source_test_pair_contract")
    for path, item in rows.items():
        if live_files.get(path) != item["sha"]:
            return reject("live_blob_mismatch")
    if not isinstance(workflows, dict) or set(workflows) != set(WORKFLOWS.values()):
        return reject("workflow_set_contract")
    core = None
    for workflow_id, name in WORKFLOWS.items():
        run = workflows.get(name)
        if (not isinstance(run, dict) or run.get("workflow_id") != workflow_id
                or run.get("name") != name or run.get("head_sha") != head_sha
                or run.get("status") != "completed"
                or run.get("conclusion") != "success"
                or type(run.get("id")) is not int or run["id"] <= 0):
            return reject("workflow_run_contract")
        if workflow_id == 400902019:
            core = run
    if (service.get("id") != SERVICE_ID or service.get("branch") != "main"
            or service.get("autoDeploy") != "no"
            or service.get("autoDeployTrigger") not in ("off", None)):
        return reject("render_service_contract")
    if (not isinstance(deploy, dict) or deploy.get("status") != "live"
            or not isinstance(deploy.get("id"), str)
            or not re.fullmatch(r"dep-[a-z0-9]{12,32}", deploy["id"])):
        return reject("render_deploy_contract")
    commit = deploy.get("commit")
    if not isinstance(commit, dict) or commit.get("id") != main_sha:
        return reject("deploy_commit_contract")
    if (not isinstance(main_sha, str) or not SHA.fullmatch(main_sha)
            or not isinstance(ancestry, dict)
            or ancestry.get("base_sha") != merge_sha
            or ancestry.get("head_sha") != main_sha
            or ancestry.get("merge_base_sha") != merge_sha
            or ancestry.get("behind_by") != 0
            or ancestry.get("status") not in ("identical", "ahead")):
        return reject("commit_ancestry_contract")
    finished = deploy.get("finishedAt")
    if not isinstance(finished, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z",
            finished):
        return reject("deploy_finished_at_format")
    try:
        datetime.fromisoformat(finished[:-1] + "+00:00")
    except ValueError:
        return reject("deploy_finished_at_value")
    return {
        "job_id": job_id,
        "branch_name": expected_branch,
        "pr_url": pr_url,
        "head_sha": head_sha,
        "ci_url": f"https://github.com/{REPO}/actions/runs/{core['id']}",
        "deploy_id": deploy.get("id"),
        "finished_at": finished,
    }


def _job_id():
    value = os.getenv("CANO_AUTODEV_JOB_ID", "")
    if not JOB_ID_RE.fullmatch(value) or str(UUID(value)) != value:
        raise EvidenceBlocked("invalid_job_id")
    return value


def _release_evidence(gh_token: str, render_token: str, job_id: str):
    branch = "cano-autodev-" + job_id.replace("-", "")
    query = quote("aydinefe2025-svg:" + branch, safe=":")
    pulls = _gh(gh_token, f"/repos/{REPO}/pulls?head={query}&base=main&state=closed&per_page=5")
    if not isinstance(pulls, list) or len(pulls) != 1:
        raise EvidenceBlocked("unique_merged_pr_not_found")
    candidate = pulls[0]
    number = candidate.get("number")
    if type(number) is not int or number <= 0:
        raise EvidenceBlocked("invalid_pr_number")
    # The search endpoint is only a locator: fetch the authoritative full PR.
    pr = _gh(gh_token, f"/repos/{REPO}/pulls/{number}")
    if not isinstance(pr, dict) or pr.get("number") != number:
        raise EvidenceBlocked("invalid_pr_detail")
    head_sha = pr.get("head", {}).get("sha") if isinstance(pr.get("head"), dict) else None
    if not isinstance(head_sha, str) or not SHA.fullmatch(head_sha):
        raise EvidenceBlocked("invalid_pr_head")

    response = _gh(gh_token, f"/repos/{REPO}/actions/runs?head_sha={head_sha}&per_page=100")
    raw_runs = response.get("workflow_runs") if isinstance(response, dict) else None
    if not isinstance(raw_runs, list):
        raise EvidenceBlocked("invalid_workflow_listing")
    workflows = {}
    for workflow_id, name in WORKFLOWS.items():
        matches = [run for run in raw_runs
                   if isinstance(run, dict) and run.get("workflow_id") == workflow_id
                   and run.get("head_sha") == head_sha]
        if not matches:
            raise EvidenceBlocked("required_workflow_missing")
        selected = max(matches, key=lambda run: run.get("run_number", 0))
        workflows[name] = {
            "workflow_id": workflow_id, "name": name, "id": selected.get("id"),
            "head_sha": selected.get("head_sha"), "status": selected.get("status"),
            "conclusion": selected.get("conclusion"),
        }
    files = _gh(gh_token, f"/repos/{REPO}/pulls/{number}/files?per_page=100")
    if not isinstance(files, list):
        raise EvidenceBlocked("invalid_pr_file_listing")

    service = _render(render_token, f"/services/{SERVICE_ID}")
    if isinstance(service, dict) and isinstance(service.get("service"), dict):
        service = service["service"]
    deploys = _render(render_token, f"/services/{SERVICE_ID}/deploys?limit=1")
    if not isinstance(deploys, list) or len(deploys) != 1:
        raise EvidenceBlocked("missing_live_deploy")
    deploy = deploys[0].get("deploy", deploys[0]) if isinstance(deploys[0], dict) else None
    if not isinstance(deploy, dict):
        raise EvidenceBlocked("invalid_deploy")
    main_ref = _gh(gh_token, f"/repos/{REPO}/git/ref/heads/main")
    main_sha = main_ref.get("object", {}).get("sha") if isinstance(main_ref, dict) else None
    if not isinstance(main_sha, str) or not SHA.fullmatch(main_sha):
        raise EvidenceBlocked("invalid_main_sha")
    merge_sha = pr.get("merge_commit_sha")
    comparison = _gh(gh_token, f"/repos/{REPO}/compare/{merge_sha}...{main_sha}")
    ancestry = {
        "base_sha": merge_sha, "head_sha": main_sha,
        "merge_base_sha": comparison.get("merge_base_commit", {}).get("sha")
        if isinstance(comparison.get("merge_base_commit"), dict) else None,
        "behind_by": comparison.get("behind_by"), "status": comparison.get("status"),
    }
    live_files = {}
    for item in files:
        if isinstance(item, dict) and isinstance(item.get("filename"), str):
            path = item["filename"]
            live = _gh(gh_token, f"/repos/{REPO}/contents/{quote(path, safe='/')}?ref={main_sha}")
            live_files[path] = live.get("sha") if isinstance(live, dict) else None
    rejected = []
    receipt = validate_evidence(
        job_id, branch, pr, workflows, service, deploy, ancestry,
        files, live_files, main_sha, diagnostics=rejected,
    )
    if receipt is None:
        reason = rejected[0] if rejected else "unknown_evidence_mismatch"
        print("CANO_AUTODEV_EVIDENCE_REJECTED=" + reason)
        raise EvidenceBlocked("release_evidence_mismatch")
    return receipt


def _connection(role: str, password: str):
    import psycopg
    raw = os.getenv("CANO_AUTODEV_DATABASE_URL", "")
    parsed = urlsplit(raw)
    database = unquote(parsed.path.lstrip("/"))
    if (parsed.scheme not in ("postgresql", "postgres")
            or not parsed.hostname or not parsed.hostname.endswith(".neon.tech")
            or database != "assistant_pg"):
        raise EvidenceBlocked("database_target_rejected")
    return psycopg.connect(
        host=parsed.hostname, port=parsed.port or 5432, dbname=database,
        user=role, password=password, sslmode="require", connect_timeout=10,
        options="-c statement_timeout=10000 -c lock_timeout=3000",
    )



def _https_gate(role: str, password: str, query: str, params: tuple):
    """Use Neon's HTTPS SQL transport with the original scoped login only."""
    import http.client
    parsed = urlsplit(os.getenv("CANO_AUTODEV_DATABASE_URL", ""))
    host = parsed.hostname or ""
    if (parsed.scheme not in ("postgresql", "postgres")
            or parsed.port not in (None, 5432)
            or unquote(parsed.path.lstrip("/")) != "assistant_pg"
            or not re.fullmatch(
                r"ep-[a-z0-9-]+[.]c-[0-9]+[.][a-z0-9-]+[.]aws[.]neon[.]tech", host)
            or role not in ("cano_release_receipt_reviewer", "cano_release_finalizer_exec")):
        raise EvidenceBlocked("database_https_target_rejected")
    pieces = query.split("%s")
    if len(pieces) != len(params) + 1:
        raise EvidenceBlocked("database_https_query_contract")
    parameterized = pieces[0] + "".join(
        f"${index}{piece}" for index, piece in enumerate(pieces[1:], 1)
    )
    # A single non-interactive transaction preserves both server-side deadlines.
    body = json.dumps({"queries": [
        {"query": "SET LOCAL statement_timeout = 10000", "params": []},
        {"query": "SET LOCAL lock_timeout = 3000", "params": []},
        {"query": parameterized, "params": list(params)},
    ]}).encode("utf-8")
    connection_string = (
        f"postgresql://{quote(role, safe='')}:{quote(password, safe='')}"
        f"@{host}/assistant_pg?sslmode=require"
    )
    headers = {
        "Content-Type": "application/json",
        "Neon-Connection-String": connection_string,
        "Neon-Raw-Text-Output": "true",
        "Neon-Array-Mode": "true",
    }
    # HTTPSConnection uses certificate validation and never follows redirects.
    api_host = "api." + host.split(".", 1)[1]
    client = http.client.HTTPSConnection(api_host, timeout=20)
    try:
        client.request("POST", "/sql", body=body, headers=headers)
        response = client.getresponse()
        if response.status != 200:
            raise EvidenceBlocked("database_https_request_rejected")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise EvidenceBlocked("database_https_response_too_large")
        data = json.loads(raw)
    except (OSError, http.client.HTTPException):
        raise EvidenceBlocked("database_https_transport_failed") from None
    except (ValueError, UnicodeError):
        raise EvidenceBlocked("database_https_response_invalid") from None
    finally:
        client.close()
    results = data.get("results") if isinstance(data, dict) else None
    result = results[2] if isinstance(results, list) and len(results) == 3 else None
    if (not isinstance(result, dict) or result.get("rowCount") != 1
            or not isinstance(result.get("fields"), list)
            or len(result["fields"]) != 1
            or not isinstance(result["fields"][0], dict)
            or result["fields"][0].get("dataTypeID") != 16
            or result.get("rows") not in ([["t"]], [["f"]])):
        raise EvidenceBlocked("database_https_result_invalid")
    return result["rows"] == [["t"]]


def _call_gate(role: str, password: str, query: str, params: tuple):
    import psycopg
    try:
        conn = _connection(role, password)
    except psycopg.OperationalError as exc:
        # Only an unreachable network before any SQL can select the alternate
        # transport. Authentication, TLS, and in-flight/commit errors fail closed.
        state = getattr(exc, "sqlstate", None)
        message = str(exc).lower()
        if (state is not None
                or any(value in message for value in (
                    "authentication", "password", "certificate", "ssl error", "tls error"))
                or _safe_operational_error_category(state, message)
                != "database_network_unreachable"):
            raise
        return _https_gate(role, password, query, params)
    with conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchone() == (True,)


def review():
    if (os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.getenv("GITHUB_REPOSITORY") != REPO):
        raise EvidenceBlocked("trusted_main_dispatch_required")
    gh_token = os.getenv("GH_TOKEN", "")
    render_token = os.getenv("RENDER_API_KEY", "")
    owner_key = os.getenv("CANO_AUTODEV_OWNER_KEY", "")
    password = os.getenv("CANO_RELEASE_RECEIPT_REVIEWER", "")
    if not all((gh_token, render_token, owner_key, password)):
        raise EvidenceBlocked("review_credentials_missing")
    receipt = _release_evidence(gh_token, render_token, _job_id())
    if not _call_gate(
        "cano_release_receipt_reviewer", password,
        """SELECT cano_release_gate.approve_autodev_receipt(
           %s::uuid,%s,%s,%s,%s,%s,%s,%s::timestamptz)""",
        (receipt["job_id"], owner_key, receipt["branch_name"],
         receipt["pr_url"], receipt["head_sha"], receipt["ci_url"],
         receipt["deploy_id"], receipt["finished_at"]),
    ):
        raise EvidenceBlocked("database_review_gate_refused")
    print("CANO_AUTODEV_REVIEW=PASS")


def finalize():
    if (os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.getenv("GITHUB_REPOSITORY") != REPO):
        raise EvidenceBlocked("trusted_main_dispatch_required")
    password = os.getenv("CANO_RELEASE_FINALIZER_EXEC", "")
    if not password:
        raise EvidenceBlocked("executor_credential_missing")
    if not _call_gate(
        "cano_release_finalizer_exec", password,
        "SELECT cano_release_gate.finalize(%s::uuid)", (_job_id(),),
    ):
        raise EvidenceBlocked("database_finalizer_refused")
    print("CANO_AUTODEV_FINALIZE=PASS")



def _safe_operational_error_category(sqlstate, message):
    """Classify libpq connection errors without logging provider details."""
    if sqlstate and sqlstate.startswith("08"):
        return "database_connection_failed"
    value = (message or "").lower()
    patterns = (
        (("could not translate host name", "name or service not known",
          "temporary failure in name resolution"), "database_dns_failure"),
        (("connection timed out", "timed out", "timeout expired", "connect timeout"),
         "database_connection_timeout"),
        (("connection refused",), "database_connection_refused"),
        (("no route to host", "network is unreachable"),
         "database_network_unreachable"),
        (("ssl", "tls", "certificate verify failed"), "database_tls_failure"),
        (("server closed the connection", "connection reset by peer"),
         "database_server_disconnected"),
        (("password authentication failed",), "database_authentication_failed"),
    )
    for needles, category in patterns:
        if any(needle in value for needle in needles):
            return category
    return "database_operational_error_unclassified"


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
        print("CANO_AUTODEV_FINALIZER_RESULT=" + str(exc))
        return 1
    except Exception as exc:
        category = type(exc).__name__
        sqlstate = getattr(exc, "sqlstate", None)
        message = str(exc).lower()
        if sqlstate == "28P01" or "password authentication failed" in message:
            category = "database_authentication_failed"
        elif sqlstate and sqlstate.startswith("08"):
            category = "database_connection_failed"
        elif category == "OperationalError":
            category = _safe_operational_error_category(sqlstate, message)
        elif isinstance(exc, OSError):
            category = "external_network_failure"
        elif category not in {"HTTPError", "InterfaceError", "ProgrammingError", "OperationalError"}:
            category = "external_or_database_failure"
        print("CANO_AUTODEV_FINALIZER_RESULT=" + category)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
