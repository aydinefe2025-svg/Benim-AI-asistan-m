-- Synthetic fixture ONLY. Run in a disposable local PostgreSQL cluster.
-- No production migration, no runtime grant, no actual owner data.
\set ON_ERROR_STOP on
SELECT (current_database()='cano_finalize_recheck' AND current_user='fixture_admin' AND inet_server_addr()='127.0.0.1'::inet AND NOT EXISTS (SELECT 1 FROM pg_class WHERE relname='cano_code_jobs')) AS fixture_ok \gset
\if :fixture_ok
\else
\echo REFUSED_NOT_EMPTY_LOCAL_FIXTURE
SELECT 1/0;
\endif
BEGIN;
SET LOCAL statement_timeout='8s';
SET LOCAL lock_timeout='2s';
CREATE TABLE public.cano_code_jobs(id uuid primary key,owner_key text not null,status text not null,attempts smallint not null,branch_name text,pr_url text,commit_sha text,ci_run_url text,deploy_id text,finished_at timestamptz,started_at timestamptz,updated_at timestamptz);
ALTER TABLE public.cano_code_jobs ENABLE ROW LEVEL SECURITY;
CREATE ROLE fixture_cas_worker_v2 NOLOGIN;
GRANT SELECT ON public.cano_code_jobs TO fixture_cas_worker_v2;
GRANT UPDATE(status,finished_at,updated_at) ON public.cano_code_jobs TO fixture_cas_worker_v2;
CREATE POLICY fixture_select ON public.cano_code_jobs FOR SELECT TO fixture_cas_worker_v2 USING (true);
CREATE POLICY fixture_worker_update ON public.cano_code_jobs FOR UPDATE TO fixture_cas_worker_v2 USING (status IN ('queued','running')) WITH CHECK (status IN ('running','pr_open','blocked'));
INSERT INTO public.cano_code_jobs VALUES('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','ci_verified',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1',NULL,NULL,'2026-11-29T00:00:00Z',now());
INSERT INTO public.cano_code_jobs VALUES('22222222-2222-4222-8222-222222222222','oidc_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb','ci_verified',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1',NULL,NULL,'2026-11-29T00:00:00Z',now());
PREPARE cano_finalize_candidate(uuid,text,smallint,text,text,text,text,text,timestamptz) AS WITH changed AS (
UPDATE public.cano_code_jobs SET status='deployed',deploy_id=$8,finished_at=$9,updated_at=clock_timestamp()
WHERE id=$1 AND owner_key=$2 AND status='ci_verified' AND attempts=$3 AND attempts=1 AND branch_name=$4 AND pr_url=$5 AND commit_sha=$6 AND ci_run_url=$7 AND deploy_id IS NULL AND finished_at IS NULL AND $8 ~ '^dep-[a-z0-9]+$' AND $9 >= started_at RETURNING id)
SELECT count(*)=1 AS changed FROM changed;
EXECUTE cano_finalize_candidate('22222222-2222-4222-8222-222222222222','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_1
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_1
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_2
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_2
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',2,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_3
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_3
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'wrong','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_4
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_4
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','wrong','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_5
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_5
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_6
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_6
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','wrong','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_7
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_7
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','bad-id','2026-11-30T12:53:16Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_8
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_8
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-28T00:00:00Z') \gset
\if :changed
  \echo FAIL_NEGATIVE_9
  SELECT 1/0;
\endif
\echo PASS_NEGATIVE_9
SAVEPOINT worker_test;
SET LOCAL ROLE fixture_cas_worker_v2;
\set ON_ERROR_STOP off
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z');
\set worker_sqlstate :SQLSTATE
\set ON_ERROR_STOP on
ROLLBACK TO worker_test;
RESET ROLE;
SELECT :'worker_sqlstate'='42501' AS denied \gset
\if :denied
\echo PASS_WORKER_DENIED
\else
SELECT 1/0;
\endif
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
\echo PASS_VALID
\else
SELECT 1/0;
\endif
EXECUTE cano_finalize_candidate('11111111-1111-4111-8111-111111111111','oidc_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',1,'cano/owner-job-11111111-1111-4111-8111-111111111111','https://github.com/example/fixture/pull/1','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','https://github.com/example/fixture/actions/runs/1','dep-fixture','2026-11-30T12:53:16Z') \gset
\if :changed
SELECT 1/0;
\else
\echo PASS_REPLAY_DENIED
\endif
SELECT (count(*) FILTER (WHERE id='11111111-1111-4111-8111-111111111111' AND status='deployed' AND deploy_id='dep-fixture')=1 AND count(*) FILTER (WHERE id='22222222-2222-4222-8222-222222222222' AND status='ci_verified' AND deploy_id IS NULL)=1) AS correct FROM public.cano_code_jobs \gset
\if :correct
\echo PASS_ROW_ISOLATION
\else
SELECT 1/0;
\endif
ROLLBACK;
\echo PG17_SYNTHETIC_CAS_13_OF_13_PASS
