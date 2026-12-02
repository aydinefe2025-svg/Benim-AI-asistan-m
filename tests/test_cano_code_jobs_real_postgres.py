"""Real multi-connection PostgreSQL acceptance for the owner-scoped code queue.

This test runs only against a disposable PostgreSQL service. It calls the
production CodeJobStore.enqueue implementation over independent psycopg
connections and drops all test objects afterward.
"""
from __future__ import annotations

import os
import threading
import time
import unittest

import psycopg

from core.cano_code_jobs import CodeJobStore, MAX_ACTIVE_JOBS


ADMIN_URL = os.getenv("CANO_CODE_JOBS_TEST_ADMIN_URL", "")
APP_URL = os.getenv("CANO_CODE_JOBS_TEST_APP_URL", "")


@unittest.skipUnless(ADMIN_URL and APP_URL, "disposable PostgreSQL service not configured")
class RealPostgresCodeJobConcurrencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_url = ADMIN_URL
        cls.app_url = APP_URL
        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS public.cano_code_jobs CASCADE")
                cur.execute("DROP FUNCTION IF EXISTS public.cano_code_jobs_test_delay()")
                cur.execute(
                    "CREATE ROLE cano_job_test_app LOGIN PASSWORD "
                    "'test-only-not-a-production-secret' NOSUPERUSER NOBYPASSRLS "
                    "NOCREATEDB NOCREATEROLE"
                )
                cur.execute("""
                    CREATE TABLE public.cano_code_jobs (
                        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                        owner_key text NOT NULL,
                        goal_hash text NOT NULL,
                        goal text NOT NULL,
                        status text NOT NULL DEFAULT 'queued',
                        attempts smallint NOT NULL DEFAULT 0,
                        branch_name text,
                        pr_url text,
                        commit_sha text,
                        ci_run_url text,
                        deploy_id text,
                        reason_code text,
                        created_at timestamptz NOT NULL DEFAULT now(),
                        updated_at timestamptz NOT NULL DEFAULT now(),
                        started_at timestamptz,
                        finished_at timestamptz,
                        UNIQUE (owner_key, goal_hash)
                    )
                """)
                cur.execute("ALTER TABLE public.cano_code_jobs ENABLE ROW LEVEL SECURITY")
                cur.execute("ALTER TABLE public.cano_code_jobs FORCE ROW LEVEL SECURITY")
                cur.execute("""
                    CREATE POLICY cano_code_jobs_test_owner ON public.cano_code_jobs
                    FOR ALL TO cano_job_test_app
                    USING (owner_key = current_setting('cano.owner_key', true))
                    WITH CHECK (owner_key = current_setting('cano.owner_key', true))
                """)
                cur.execute("""
                    CREATE FUNCTION public.cano_code_jobs_test_delay()
                    RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                        PERFORM pg_sleep(0.12);
                        RETURN NEW;
                    END
                    $$
                """)
                cur.execute("""
                    CREATE TRIGGER cano_code_jobs_test_delay_before_insert
                    BEFORE INSERT ON public.cano_code_jobs
                    FOR EACH ROW EXECUTE FUNCTION public.cano_code_jobs_test_delay()
                """)
                cur.execute("GRANT USAGE ON SCHEMA public TO cano_job_test_app")
                cur.execute(
                    "GRANT SELECT, INSERT ON public.cano_code_jobs TO cano_job_test_app"
                )

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS public.cano_code_jobs CASCADE")
                cur.execute("DROP FUNCTION IF EXISTS public.cano_code_jobs_test_delay()")
                cur.execute("DROP OWNED BY cano_job_test_app")
                cur.execute("DROP ROLE IF EXISTS cano_job_test_app")

    def setUp(self):
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("TRUNCATE public.cano_code_jobs")

    @staticmethod
    def owner_key(character: str) -> str:
        return "oidc_" + character * 64

    def store(self, owner_key, connect=None):
        return CodeJobStore(self.app_url, owner_key, connect=connect)

    def run_concurrently(self, owner_key, goals):
        barrier = threading.Barrier(len(goals))
        lock = threading.Lock()
        pids = []
        intervals = []
        results = []

        def connect(url):
            conn = psycopg.connect(url, connect_timeout=5)
            with conn.cursor() as cur:
                cur.execute("SELECT pg_backend_pid()")
                pid = cur.fetchone()[0]
            with lock:
                pids.append(pid)
            barrier.wait(timeout=15)
            return conn

        queue = self.store(owner_key, connect=connect)

        def run(goal):
            started = time.monotonic()
            try:
                receipt = queue.enqueue(goal)
                result = ("ok", receipt)
            except Exception as exc:
                result = ("error", type(exc).__name__, str(exc))
            ended = time.monotonic()
            with lock:
                results.append(result)
                intervals.append((started, ended))

        threads = [threading.Thread(target=run, args=(goal,)) for goal in goals]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(len(pids), len(goals))
        self.assertEqual(len(set(pids)), len(goals))
        self.assertLess(max(start for start, _ in intervals),
                        min(end for _, end in intervals))
        return results

    def test_same_goal_is_idempotent_on_independent_connections(self):
        goal = "Düzeltme görevi aynı içerikle tek kez oluşturulsun"
        results = self.run_concurrently(self.owner_key("a"), [goal, goal])
        self.assertEqual([kind for kind, *_ in results].count("ok"), 2)
        receipts = [result[1] for result in results]
        self.assertEqual(receipts[0]["id"], receipts[1]["id"])
        self.assertEqual(sorted(receipt["duplicate"] for receipt in receipts),
                         [False, True])
        self.assertEqual(len(self.store(self.owner_key("a")).recent()), 1)
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM public.cano_code_jobs")
            self.assertEqual(cur.fetchone()[0], 1)

    def test_four_independent_submissions_never_exceed_three_active_jobs(self):
        owner = self.owner_key("b")
        goals = [f"Farklı doğrulanabilir test görevi {i}" for i in range(4)]
        results = self.run_concurrently(owner, goals)
        self.assertEqual([item[0] for item in results].count("ok"), MAX_ACTIVE_JOBS)
        errors = [item for item in results if item[0] == "error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0][1], "RuntimeError")
        self.assertEqual(errors[0][2], "CANO development queue is at its active-job limit")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM public.cano_code_jobs "
                "WHERE status IN ('queued','running','pr_open','ci_verified')"
            )
            self.assertEqual(cur.fetchone()[0], MAX_ACTIVE_JOBS)

    def test_owner_rls_hides_and_separates_other_users_jobs(self):
        owner_a = self.owner_key("c")
        owner_b = self.owner_key("d")
        goal = "Kullanıcıya özel bağımsız doğrulama görevi"
        first = self.store(owner_a).enqueue(goal)
        self.assertEqual(self.store(owner_b).recent(), [])
        second = self.store(owner_b).enqueue(goal)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(self.store(owner_a).recent()), 1)
        self.assertEqual(len(self.store(owner_b).recent()), 1)


if __name__ == "__main__":
    unittest.main()
