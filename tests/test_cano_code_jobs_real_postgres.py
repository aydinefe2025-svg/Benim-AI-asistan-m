"""Real multi-connection PostgreSQL acceptance for the owner-scoped code queue.

Runs only in an explicitly opted-in, disposable PostgreSQL database. It calls
production CodeJobStore.enqueue over independent psycopg connections and
cleans up only objects created by this test.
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
DISPOSABLE_OPT_IN = os.getenv("CANO_CODE_JOBS_TEST_DISPOSABLE", "") == "1"
EXPECTED_DATABASE = "cano_code_jobs_test"


@unittest.skipUnless(ADMIN_URL and APP_URL, "disposable PostgreSQL service not configured")
class RealPostgresCodeJobConcurrencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DISPOSABLE_OPT_IN:
            raise RuntimeError("real PostgreSQL tests require explicit disposable-target opt-in")

        cls.admin_url = ADMIN_URL
        cls.app_url = APP_URL
        cls.created_role = False
        cls.created_table = False
        cls.created_function = False

        # Validate the target and require an empty, dedicated database before
        # registering cleanup or issuing any DDL. Never drop pre-existing objects.
        with psycopg.connect(cls.admin_url) as conn, conn.cursor() as cur:
            database = conn.info.dbname
            if conn.info.host not in ("localhost", "127.0.0.1", "::1"):
                raise RuntimeError(
                    f"refusing non-local PostgreSQL host {conn.info.host!r}"
                )
            if database != EXPECTED_DATABASE:
                raise RuntimeError(
                    f"refusing non-disposable database {database!r}; "
                    f"expected {EXPECTED_DATABASE!r}"
                )
            cur.execute("SELECT inet_server_addr()::text")
            cls.server_address = cur.fetchone()[0]
            cur.execute(
                """
                SELECT to_regclass('public.cano_code_jobs'),
                       to_regprocedure('public.cano_code_jobs_test_delay()'),
                       EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cano_job_test_app')
                """
            )
            table, function, role_exists = cur.fetchone()
            if table is not None or function is not None or role_exists:
                raise RuntimeError("disposable PostgreSQL target is not empty")

        # unittest runs class cleanups even when setUpClass later raises.
        cls.addClassCleanup(cls._cleanup_created_objects)

        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "CREATE ROLE cano_job_test_app LOGIN PASSWORD "
                    "'test-only-not-a-production-secret' NOSUPERUSER NOBYPASSRLS "
                    "NOCREATEDB NOCREATEROLE"
                )
                cls.created_role = True

                # Validate the app URL before any production CodeJobStore calls.
                with psycopg.connect(cls.app_url) as app_conn, app_conn.cursor() as app_cur:
                    if (
                        app_conn.info.host not in ("localhost", "127.0.0.1", "::1")
                        or app_conn.info.dbname != EXPECTED_DATABASE
                    ):
                        raise RuntimeError("application URL does not target the disposable local database")
                    app_cur.execute(
                        """
                        SELECT current_database(), inet_server_addr()::text,
                               current_user, rol.rolsuper, rol.rolbypassrls
                        FROM pg_roles AS rol
                        WHERE rol.rolname = current_user
                        """
                    )
                    app_database, app_server_address, app_role, is_superuser, bypasses_rls = app_cur.fetchone()
                    if (
                        app_database != EXPECTED_DATABASE
                        or app_server_address != cls.server_address
                        or app_role != "cano_job_test_app"
                        or is_superuser
                        or bypasses_rls
                    ):
                        raise RuntimeError("application connection is not the bounded non-superuser test role")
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
                cls.created_table = True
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
                cls.created_function = True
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
    def _cleanup_created_objects(cls):
        # Recheck the opt-in and target identity immediately before cleanup.
        if not getattr(cls, "created_role", False) and not getattr(cls, "created_table", False):
            return
        if not DISPOSABLE_OPT_IN:
            raise RuntimeError("refusing PostgreSQL test cleanup without disposable-target opt-in")
        with psycopg.connect(cls.admin_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                if conn.info.host not in ("localhost", "127.0.0.1", "::1"):
                    raise RuntimeError("refusing cleanup through a non-local PostgreSQL host")
                if conn.info.dbname != EXPECTED_DATABASE:
                    raise RuntimeError("refusing cleanup outside the validated disposable database")
                cur.execute("SELECT inet_server_addr()::text")
                if cur.fetchone()[0] != getattr(cls, "server_address", None):
                    raise RuntimeError("refusing cleanup on an unexpected PostgreSQL server")
                if getattr(cls, "created_table", False):
                    cur.execute("DROP TABLE public.cano_code_jobs CASCADE")
                if getattr(cls, "created_function", False):
                    cur.execute("DROP FUNCTION public.cano_code_jobs_test_delay()")
                if getattr(cls, "created_role", False):
                    cur.execute("DROP OWNED BY cano_job_test_app")
                    cur.execute("DROP ROLE cano_job_test_app")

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

    def test_database_rls_hides_and_rejects_other_owners_rows(self):
        owner_a = self.owner_key("c")
        owner_b = self.owner_key("d")
        first = self.store(owner_a).enqueue("Kullanıcıya özel bağımsız doğrulama görevi")
        self.assertEqual(self.store(owner_b).recent(), [])
        second = self.store(owner_b).enqueue("Kullanıcıya özel bağımsız doğrulama görevi")
        self.assertNotEqual(first["id"], second["id"])

        # Bypass CodeJobStore's owner predicates to verify PostgreSQL RLS itself.
        with psycopg.connect(self.app_url, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT set_config('cano.owner_key', %s, false)", (owner_b,))
            cur.execute("SELECT id FROM public.cano_code_jobs")
            visible_ids = {str(row[0]) for row in cur.fetchall()}
            self.assertEqual(visible_ids, {second["id"]})
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                cur.execute(
                    """
                    INSERT INTO public.cano_code_jobs (owner_key, goal_hash, goal)
                    VALUES (%s, %s, %s)
                    """,
                    (owner_a, "cross-owner-direct-insert", "must be rejected by RLS"),
                )

        self.assertEqual(len(self.store(owner_a).recent()), 1)
        self.assertEqual(len(self.store(owner_b).recent()), 1)


    def test_native_worker_serializes_owner_until_prior_job_is_terminal(self):
        """Production claim_one over two genuine restricted PostgreSQL connections.

        Use only this disposable database and a real least-privilege worker
        policy. Two authorized jobs may queue, but only one may be in flight.
        """
        from scripts.cano_autodev_worker import NeonJobStore
        owner = self.owner_key("e")
        first = self.store(owner).enqueue("Fix core/cano_development_status.py first fixture")
        second = self.store(owner).enqueue("Fix core/cano_development_status.py second fixture")
        self.store(self.owner_key("f")).enqueue("Fix core/cano_development_status.py other owner")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cano_autodev_worker')")
            self.assertFalse(cur.fetchone()[0], "Refuse existing worker role")
            cur.execute("CREATE ROLE cano_autodev_worker LOGIN PASSWORD 'fixture-worker-only' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE")
            cur.execute("GRANT USAGE ON SCHEMA public TO cano_autodev_worker")
            cur.execute("GRANT SELECT (id,owner_key,goal,status,attempts,created_at,started_at,pr_url,branch_name,commit_sha,ci_run_url,updated_at) ON public.cano_code_jobs TO cano_autodev_worker")
            cur.execute("GRANT UPDATE (status,attempts,started_at,updated_at,branch_name,pr_url,commit_sha,reason_code,finished_at) ON public.cano_code_jobs TO cano_autodev_worker")
            # All owner keys here are fixed synthetic strings.
            cur.execute("CREATE POLICY cano_autodev_worker_select ON public.cano_code_jobs FOR SELECT TO cano_autodev_worker USING (owner_key = 'oidc_"+"e"*64+"')")
            cur.execute("CREATE POLICY cano_autodev_worker_update ON public.cano_code_jobs FOR UPDATE TO cano_autodev_worker USING (owner_key = 'oidc_"+"e"*64+"' AND status IN ('queued','running')) WITH CHECK (owner_key = 'oidc_"+"e"*64+"' AND status IN ('running','pr_open','blocked'))")

        def cleanup_worker():
            with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
                cur.execute("DROP POLICY cano_autodev_worker_select ON public.cano_code_jobs")
                cur.execute("DROP POLICY cano_autodev_worker_update ON public.cano_code_jobs")
                cur.execute("DROP OWNED BY cano_autodev_worker")
                cur.execute("DROP ROLE cano_autodev_worker")
        self.addCleanup(cleanup_worker)

        worker_url = psycopg.conninfo.make_conninfo(self.admin_url, user="cano_autodev_worker", password="fixture-worker-only")
        def connect():
            return psycopg.connect(worker_url, connect_timeout=5)
        store = NeonJobStore.__new__(NeonJobStore)
        store.owner_key = owner
        store._connect = connect
        store.verify_worker_role()
        barrier = threading.Barrier(2)
        outcomes, errors = [], []
        lock = threading.Lock()

        def claim():
            worker = NeonJobStore.__new__(NeonJobStore)
            worker.owner_key = owner
            def simultaneous_connection():
                conn = connect()
                try:
                    barrier.wait(timeout=10)
                except Exception:
                    conn.close()
                    raise
                return conn
            worker._connect = simultaneous_connection
            try:
                value = worker.claim_one()
                with lock:
                    outcomes.append(value)
            except Exception as exc:
                with lock:
                    errors.append(type(exc).__name__)

        threads = [threading.Thread(target=claim) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(len(outcomes), 2)
        claimed = [job for job in outcomes if job is not None]
        self.assertEqual(len(claimed), 1, "Only one in-flight job per owner")
        self.assertIn(claimed[0].id, (first["id"], second["id"]))
        for state in ("running", "pr_open", "ci_verified"):
            with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
                cur.execute("UPDATE public.cano_code_jobs SET status=%s WHERE id=%s::uuid", (state, claimed[0].id))
            self.assertIsNone(store.claim_one(), state)
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("UPDATE public.cano_code_jobs SET status='deployed' WHERE id=%s::uuid", (claimed[0].id,))
        following = store.claim_one()
        self.assertIsNotNone(following)
        self.assertNotEqual(following.id, claimed[0].id)
        self.assertIsNone(store.claim_one())
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT owner_key,status,attempts FROM public.cano_code_jobs ORDER BY owner_key,status")
            self.assertEqual(cur.fetchall(), [(owner,"deployed",1),(owner,"running",1),(self.owner_key("f"),"queued",0)])


    def test_native_next_cycle_requires_verified_terminal_receipt_and_owner_scope(self):
        """Actual restricted worker login; no production DB or synthetic completion claim."""
        from pathlib import Path
        from core.cano_code_jobs import _CYCLE_SUFFIX, _normalize
        from core.cano_solution_dispatch import SELF_DEVELOPMENT_GOAL
        import hashlib
        migration = Path(__file__).resolve().parents[1] / "scripts/cano_native_next_cycle.sql"
        self.assertTrue(migration.is_file(), "Bounded native next-cycle RPC is missing")
        owner = self.owner_key("a")
        other = self.owner_key("b")
        first = self.store(owner).enqueue(SELF_DEVELOPMENT_GOAL)
        self.store(other).enqueue(SELF_DEVELOPMENT_GOAL)
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cano_autodev_worker')")
            self.assertFalse(cur.fetchone()[0], "Refuse existing worker role")
            cur.execute("SELECT to_regnamespace('cano_native_queue')")
            self.assertIsNone(cur.fetchone()[0], "Refuse existing schema")
            cur.execute("CREATE ROLE cano_autodev_worker LOGIN PASSWORD 'fixture-next-cycle-only' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE")
            cur.execute("CREATE POLICY cano_autodev_worker_select ON public.cano_code_jobs FOR SELECT TO cano_autodev_worker USING (owner_key = 'oidc_"+"a"*64+"')")
            cur.execute("SELECT to_regnamespace('cano_release_gate')")
            self.assertIsNone(cur.fetchone()[0], "Refuse existing release schema")
            cur.execute("CREATE SCHEMA cano_release_gate")
            cur.execute("""CREATE TABLE cano_release_gate.approved_receipt (
                job_id uuid PRIMARY KEY, owner_key text, pr_url text,
                head_sha text, ci_url text, deploy_id text,
                deploy_finished_at timestamptz, approved_at timestamptz,
                expires_at timestamptz, consumed_at timestamptz)""")
            cur.execute(migration.read_text("utf-8"))
        def cleanup():
            with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
                cur.execute("DROP SCHEMA cano_native_queue CASCADE")
                cur.execute("DROP SCHEMA cano_release_gate CASCADE")
                cur.execute("DROP POLICY cano_autodev_worker_select ON public.cano_code_jobs")
                cur.execute("DROP OWNED BY cano_autodev_worker")
                cur.execute("DROP ROLE cano_autodev_worker")
        self.addCleanup(cleanup)
        url = psycopg.conninfo.make_conninfo(self.admin_url, user="cano_autodev_worker", password="fixture-next-cycle-only")
        def advance(key):
            from scripts.cano_autodev_worker import NeonJobStore
            worker = NeonJobStore.__new__(NeonJobStore)
            worker.owner_key = key
            worker._connect = lambda: psycopg.connect(url, connect_timeout=5)
            return worker.enqueue_next_cycle()
        self.assertFalse(advance(owner), "Queued job must not advance")
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            advance(other)
        with psycopg.connect(url) as conn, conn.cursor() as cur:
            cur.execute("SELECT has_any_column_privilege(current_user,'public.cano_code_jobs','INSERT')")
            self.assertFalse(cur.fetchone()[0])
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("UPDATE public.cano_code_jobs SET status='deployed', attempts=1, created_at=now()-interval '3 hours', started_at=now()-interval '2 hours', finished_at=now()-interval '1 hour' WHERE id=%s::uuid", (first["id"],))
        self.assertFalse(advance(owner), "A status label without receipts is not a release")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("UPDATE public.cano_code_jobs SET pr_url='https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/123', ci_run_url='https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/456', deploy_id='dep-abcdefghijklmnop', commit_sha=%s, branch_name=%s, finished_at=now()-interval '5 minutes' WHERE id=%s::uuid", ("a"*40, "cano-autodev-"+first["id"].replace("-",""), first["id"]))
        self.assertFalse(advance(owner), "Respect cooldown")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("UPDATE public.cano_code_jobs SET finished_at=now()-interval '1 hour' WHERE id=%s::uuid", (first["id"],))
        self.assertFalse(advance(owner), "Missing independent consumed release receipt")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("""INSERT INTO cano_release_gate.approved_receipt
                SELECT id,owner_key,pr_url,commit_sha,ci_run_url,deploy_id,
                       finished_at,now()-interval '2 minutes',now()+interval '3 minutes',NULL
                FROM public.cano_code_jobs WHERE id=%s::uuid""", (first["id"],))
        self.assertFalse(advance(owner), "Unconsumed approval cannot advance")
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("UPDATE cano_release_gate.approved_receipt SET consumed_at=now()-interval '1 minute' WHERE job_id=%s::uuid", (first["id"],))
        barrier = threading.Barrier(2)
        results, errors = [], []
        def concurrent():
            try:
                barrier.wait(timeout=10)
                results.append(advance(owner))
            except Exception as exc:
                errors.append(type(exc).__name__)
        threads = [threading.Thread(target=concurrent) for _ in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=15)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual([], errors)
        self.assertEqual([False, True], sorted(results))
        expected = SELF_DEVELOPMENT_GOAL + "\nDöngü 2" + _CYCLE_SUFFIX
        with psycopg.connect(self.admin_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT goal,goal_hash,status,attempts FROM public.cano_code_jobs WHERE owner_key=%s AND status='queued'", (owner,))
            self.assertEqual([(expected,hashlib.sha256(_normalize(expected).encode("utf-8")).hexdigest(),"queued",0)], cur.fetchall())
            cur.execute("SELECT count(*) FROM public.cano_code_jobs WHERE owner_key=%s", (other,))
            self.assertEqual(1,cur.fetchone()[0])
        self.assertFalse(advance(owner), "Already queued; no duplicate")


if __name__ == "__main__":
    unittest.main()
