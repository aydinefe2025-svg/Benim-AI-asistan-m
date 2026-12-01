"""Real disposable PostgreSQL acceptance for CANO's web code-job intake.

This deliberately tests persistent, owner-scoped queue creation, NOT a live
authenticated browser or a real autonomous worker/deployment. Synthetic only.
Never run against a production host, even if an environment variable points there.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg

from core.cano_code_jobs import CodeJobStore

ROOT = Path(__file__).resolve().parents[1]
OWNER_A = "oidc_" + "a" * 64
OWNER_B = "oidc_" + "b" * 64
GOAL = "Verify CANO code job isolation using disposable PostgreSQL"


def _disposable_only(database_url: str) -> None:
    host = urlsplit(database_url).hostname
    if (os.environ.get("GITHUB_ACTIONS", "").lower() != "true"
            or host not in {"localhost", "127.0.0.1"}):
        raise PermissionError("Code-job integration requires disposable local CI PostgreSQL")


def _app_connection(database_url: str):
    connection = psycopg.connect(database_url, connect_timeout=8)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET ROLE agent_task_app")
        return connection
    except BaseException:
        connection.close()
        raise


def run(database_url: str) -> dict:
    _disposable_only(database_url)
    # New GitHub Actions postgres service: a never-reused synthetic database.
    with psycopg.connect(database_url, connect_timeout=8) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='agent_task_app'")
            if cursor.fetchone() is None:
                cursor.execute("CREATE ROLE agent_task_app NOLOGIN")
            cursor.execute("SELECT to_regclass('public.cano_code_jobs')")
            if cursor.fetchone()[0] is None:
                cursor.execute(
                    (ROOT / "scripts" / "provision_cano_code_jobs.sql").read_text(
                        encoding="utf-8"
                    )
                )
            cursor.execute(
                "SELECT has_table_privilege('agent_task_app', "
                "'public.cano_code_jobs', 'UPDATE'), "
                "has_table_privilege('agent_task_app', "
                "'public.cano_code_jobs', 'DELETE')"
            )
            assert cursor.fetchone() == (False, False), "Web app can mutate code-job states"

    import uuid
    run_tag = uuid.uuid4().hex
    owner_a = "oidc_" + run_tag + uuid.uuid4().hex
    owner_b = "oidc_" + run_tag + uuid.uuid4().hex
    test_goal = GOAL + " run " + run_tag
    a = CodeJobStore(database_url, owner_a, connect=_app_connection)
    b = CodeJobStore(database_url, owner_b, connect=_app_connection)
    a.verify_schema()
    b.verify_schema()
    first = a.enqueue(test_goal)
    assert first["status"] == "queued" and not first["duplicate"], "First code job failed"
    duplicate = a.enqueue(test_goal)
    assert duplicate["duplicate"] and duplicate["id"] == first["id"], "Duplicate code job inserted"
    assert b.recent() == [], "Owner B saw owner A's job"
    other = b.enqueue(test_goal)
    assert other["status"] == "queued" and other["id"] != first["id"], "Other owner lost job"
    assert [item["id"] for item in a.recent()] == [first["id"]], "Owner A saw foreign job"
    assert [item["id"] for item in b.recent()] == [other["id"]], "Owner B saw foreign job"

    # Verify RLS also applies to raw SQL under the restricted web app role,
    # independently of CodeJobStore's owner-filtered query implementation.
    with _app_connection(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('cano.owner_key', %s, true)", (OWNER_A,))
            cursor.execute(
                "SELECT count(*) FROM public.cano_code_jobs WHERE id::text=%s",
                (other["id"],),
            )
            assert cursor.fetchone()[0] == 0, "RLS leaked another owner's code job"

    rejected_foreign_insert = False
    try:
        with _app_connection(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('cano.owner_key', %s, true)", (OWNER_A,))
                cursor.execute(
                    "INSERT INTO public.cano_code_jobs(owner_key,goal_hash,goal) "
                    "VALUES(%s,%s,%s)",
                    (OWNER_B, "c" * 64, "Forbidden cross-owner code instruction"),
                )
    except psycopg.errors.InsufficientPrivilege:
        rejected_foreign_insert = True
    assert rejected_foreign_insert, "RLS accepted a cross-owner code job"

    # Verify committed rows are visible through a fresh privileged connection;
    # never print owner keys, connection strings or private records.
    with psycopg.connect(database_url, connect_timeout=8) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM public.cano_code_jobs "
                "WHERE id::text IN (%s,%s)",
                (first["id"], other["id"]),
            )
            assert cursor.fetchone()[0] == 2, "Committed job readback failed"

    concurrency = _run_concurrent_enqueue_acceptance(database_url, test_goal)
    return {
        "status": "verified",
        "database": "disposable_pg",
        "owner_rls_read": True,
        "owner_rls_insert": True,
        "web_role_state_mutation_denied": True,
        "repeat_submission_deduplicated": True,
        "fresh_connection_readback": True,
        "real_browser_submitted": False,
        "real_worker_executed": False,
        "production_data_mutated": False,
        "concurrency": concurrency,
    }


def _run_concurrent_enqueue_acceptance(database_url: str, test_goal: str) -> dict:
    """Exercise real enqueue calls on overlapping, independent PG backends."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    import time
    import uuid

    owner_duplicate = "oidc_" + uuid.uuid4().hex * 2
    owner_limit = "oidc_" + uuid.uuid4().hex * 2
    application_name = "cano_code_jobs_cycle7"
    connect_pids: list[int] = []
    pids_lock = threading.Lock()

    def make_connect(barrier):
        def connect(url):
            connection = psycopg.connect(url, connect_timeout=8)
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET ROLE agent_task_app")
                    cursor.execute("SET application_name TO 'cano_code_jobs_cycle7'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                with pids_lock:
                    connect_pids.append(pid)
                barrier.wait(timeout=10)
                return connection
            except BaseException:
                connection.close()
                raise
        return connect

    def batch(owner_key, goals):
        barrier = threading.Barrier(len(goals))
        store = CodeJobStore(database_url, owner_key, connect=make_connect(barrier))

        def submit(goal):
            try:
                return ("ok", store.enqueue(goal))
            except RuntimeError as exc:
                return ("runtime_error", str(exc))
            except Exception as exc:
                return ("unexpected_error", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=len(goals)) as executor:
            futures = [executor.submit(submit, goal) for goal in goals]
            deadline = time.monotonic() + 20
            max_open_transactions = 0
            max_sessions = 0
            while not all(future.done() for future in futures):
                with psycopg.connect(database_url, connect_timeout=8) as observer:
                    with observer.cursor() as cursor:
                        cursor.execute(
                            "SELECT count(*) FILTER (WHERE xact_start IS NOT NULL), "
                            "count(DISTINCT pid) "
                            "FROM pg_stat_activity "
                            "WHERE application_name=%s AND pid<>pg_backend_pid()",
                            (application_name,),
                        )
                        open_transactions, sessions = cursor.fetchone()
                max_open_transactions = max(max_open_transactions, open_transactions)
                max_sessions = max(max_sessions, sessions)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Concurrent enqueue acceptance timed out")
                time.sleep(0.01)
            results = [future.result(timeout=1) for future in futures]
        return results, max_open_transactions, max_sessions

    with psycopg.connect(database_url, connect_timeout=8) as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE OR REPLACE FUNCTION public.cano_cycle7_enqueue_delay()
                RETURNS trigger LANGUAGE plpgsql AS $cano_body$
                BEGIN
                    PERFORM pg_sleep(0.35);
                    RETURN NEW;
                END
                $cano_body$
            """)
            cursor.execute(
                "CREATE TRIGGER cano_cycle7_enqueue_delay "
                "BEFORE INSERT ON public.cano_code_jobs "
                "FOR EACH ROW EXECUTE FUNCTION public.cano_cycle7_enqueue_delay()"
            )

    try:
        duplicate_goals = [test_goal] * 4
        duplicate_results, overlap, sessions = batch(owner_duplicate, duplicate_goals)
        assert len(set(connect_pids[-4:])) == 4, "Duplicate race reused a PostgreSQL backend"
        assert overlap >= 2, "No overlapping PostgreSQL transactions were observed"
        assert sessions >= 2, "No simultaneous PostgreSQL sessions were observed"
        assert all(result[0] == "ok" for result in duplicate_results), (
            "A duplicate submission unexpectedly failed"
        )
        duplicate_receipts = [result[1] for result in duplicate_results]
        ids = {receipt["id"] for receipt in duplicate_receipts}
        assert len(ids) == 1, "Concurrent duplicate created multiple queue IDs"
        assert sum(not receipt["duplicate"] for receipt in duplicate_receipts) == 1, (
            "Concurrent duplicate did not produce exactly one insertion"
        )

        limit_goals = [test_goal + " concurrent target " + str(index) for index in range(4)]
        limit_results, _, _ = batch(owner_limit, limit_goals)
        created = [result[1] for result in limit_results if result[0] == "ok"]
        rejected = [result for result in limit_results if result[0] == "runtime_error"]
        unexpected = [result for result in limit_results
                      if result[0] not in ("ok", "runtime_error")]
        assert not unexpected, "Concurrent active-limit test had unexpected failures"
        assert len(created) == 3, "Concurrent enqueue exceeded or underfilled the three-job limit"
        assert len(rejected) == 1, "Fourth active job was not rejected exactly once"
        assert all(receipt["status"] == "queued" for receipt in created)
        assert len({receipt["id"] for receipt in created}) == 3

        with psycopg.connect(database_url, connect_timeout=8) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM public.cano_code_jobs WHERE owner_key=%s",
                    (owner_duplicate,),
                )
                duplicate_rows = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT count(*) FROM public.cano_code_jobs WHERE owner_key=%s "
                    "AND status IN ('queued','running','pr_open','ci_verified')",
                    (owner_limit,),
                )
                active_rows = cursor.fetchone()[0]
        assert duplicate_rows == 1, "Duplicate owner has more than one persisted task"
        assert active_rows == 3, "Concurrent active task count is not exactly three"
        return {
            "independent_backend_pids": 4,
            "overlapping_transactions_observed": overlap,
            "simultaneous_sessions_observed": sessions,
            "concurrent_duplicate_single_receipt": True,
            "three_active_limit_enforced": True,
        }
    finally:
        with psycopg.connect(database_url, connect_timeout=8) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DROP TRIGGER IF EXISTS cano_cycle7_enqueue_delay "
                    "ON public.cano_code_jobs"
                )
                cursor.execute(
                    "DROP FUNCTION IF EXISTS public.cano_cycle7_enqueue_delay()"
                )


if __name__ == "__main__":
    url = os.environ.get("TEST_TASK_DATABASE_URL", "")
    try:
        print(json.dumps(run(url), sort_keys=True))
    except AssertionError as exc:
        # Assertion messages are fixed source literals; never print DB values.
        print(json.dumps({
            "status": "failed",
            "error_type": "AssertionError",
            "assertion": str(exc),
        }, sort_keys=True))
        raise SystemExit(1)
    except Exception as exc:
        # Never include database credentials in logs, including driver errors.
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        raise SystemExit(1)
