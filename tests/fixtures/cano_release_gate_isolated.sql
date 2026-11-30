\set ON_ERROR_STOP on
SELECT (current_database()='cano_finalize_recheck' AND current_user='fixture_admin' AND inet_server_addr()='127.0.0.1'::inet AND to_regclass('public.cano_code_jobs') IS NULL AND to_regnamespace('cano_release_gate') IS NULL) AS fixture_ok \gset
\if :fixture_ok
\else
SELECT 1/0;
\endif
BEGIN;
SET LOCAL statement_timeout='8s';
SET LOCAL lock_timeout='2s';
CREATE ROLE cano_release_finalizer_owner NOLOGIN NOBYPASSRLS;
CREATE ROLE cano_release_finalizer_exec NOLOGIN NOBYPASSRLS;
CREATE ROLE cano_release_receipt_reviewer NOLOGIN NOBYPASSRLS;
CREATE ROLE fixture_old_worker NOLOGIN NOBYPASSRLS;
CREATE TABLE public.cano_code_jobs(id uuid PRIMARY KEY,owner_key text NOT NULL,status text NOT NULL,attempts smallint NOT NULL,branch_name text,pr_url text,commit_sha text,ci_run_url text,deploy_id text,finished_at timestamptz,started_at timestamptz,updated_at timestamptz);
ALTER TABLE public.cano_code_jobs ENABLE ROW LEVEL SECURITY;
INSERT INTO public.cano_code_jobs SELECT id::uuid,'oidc_'||repeat('a',64),'ci_verified',1,'cano/owner-job-'||id,'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7',repeat('a',40),'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/10',NULL,NULL,clock_timestamp()-interval '1 day',clock_timestamp() FROM (VALUES ('11111111-1111-4111-8111-111111111111'),('22222222-2222-4222-8222-222222222222'),('33333333-3333-4333-8333-333333333333'),('55555555-5555-4555-8555-555555555555')) v(id);
\ir ../../scripts/cano_release_gate_candidate.sql
-- Force a deterministic delay after the job UPDATE begins, before receipt consumption.
CREATE FUNCTION public.fixture_delay_release() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN IF NEW.id='55555555-5555-4555-8555-555555555555'::uuid THEN PERFORM pg_sleep(1.5); END IF; RETURN NEW; END $$;
CREATE TRIGGER fixture_delay_release BEFORE UPDATE ON public.cano_code_jobs FOR EACH ROW EXECUTE FUNCTION public.fixture_delay_release();
-- Reviewer can approve but cannot complete a job.
SET SESSION AUTHORIZATION cano_release_receipt_reviewer;
INSERT INTO cano_release_gate.approved_receipt(job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,deploy_finished_at,expires_at)
SELECT id::uuid,owner,'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7',repeat('a',40),'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/10','dep-abcdefghijkl',clock_timestamp()-interval '1 hour',clock_timestamp()+lifetime FROM (VALUES ('11111111-1111-4111-8111-111111111111','oidc_'||repeat('a',64),interval '5 minutes'),('22222222-2222-4222-8222-222222222222','oidc_'||repeat('b',64),interval '5 minutes'),('33333333-3333-4333-8333-333333333333','oidc_'||repeat('a',64),interval '-1 second')) v(id,owner,lifetime);
DO $$BEGIN
  BEGIN PERFORM cano_release_gate.finalize('11111111-1111-4111-8111-111111111111'); RAISE EXCEPTION 'reviewer could finalize'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END$$;
RESET SESSION AUTHORIZATION;
\echo PASS_REVIEWER_DENIED
SET SESSION AUTHORIZATION fixture_old_worker;
DO $$BEGIN
  BEGIN PERFORM cano_release_gate.finalize('11111111-1111-4111-8111-111111111111'); RAISE EXCEPTION 'old worker could finalize'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END$$;
RESET SESSION AUTHORIZATION;
\echo PASS_OLD_WORKER_DENIED
SET SESSION AUTHORIZATION cano_release_finalizer_exec;
DO $$BEGIN
  BEGIN UPDATE public.cano_code_jobs SET status='deployed'; RAISE EXCEPTION 'executor can directly update'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  BEGIN DELETE FROM cano_release_gate.approved_receipt; RAISE EXCEPTION 'executor can delete approvals'; EXCEPTION WHEN insufficient_privilege THEN NULL; END;
END$$;
\echo PASS_EXEC_DIRECT_WRITE_DENIED
DO $$BEGIN
  IF cano_release_gate.finalize('44444444-4444-4444-8444-444444444444') THEN RAISE EXCEPTION 'unapproved accepted'; END IF;
  IF cano_release_gate.finalize('22222222-2222-4222-8222-222222222222') THEN RAISE EXCEPTION 'wrong owner accepted'; END IF;
  IF cano_release_gate.finalize('33333333-3333-4333-8333-333333333333') THEN RAISE EXCEPTION 'expired receipt accepted'; END IF;
  IF NOT cano_release_gate.finalize('11111111-1111-4111-8111-111111111111') THEN RAISE EXCEPTION 'valid approved receipt not completed'; END IF;
  IF cano_release_gate.finalize('11111111-1111-4111-8111-111111111111') THEN RAISE EXCEPTION 'replay accepted'; END IF;
END$$;
RESET SESSION AUTHORIZATION;
\echo PASS_APPROVED_ONLY_AND_REPLAY
SET SESSION AUTHORIZATION cano_release_receipt_reviewer;
INSERT INTO cano_release_gate.approved_receipt(job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,deploy_finished_at,expires_at)
VALUES ('55555555-5555-4555-8555-555555555555','oidc_'||repeat('a',64),'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/7',repeat('a',40),'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/10','dep-abcdefghijkl',clock_timestamp()-interval '1 hour',clock_timestamp()+interval '1 second');
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION cano_release_finalizer_exec;
DO $$BEGIN
  BEGIN
    IF cano_release_gate.finalize('55555555-5555-4555-8555-555555555555') THEN RAISE EXCEPTION 'expired during update accepted'; END IF;
  EXCEPTION WHEN SQLSTATE 'P0002' THEN NULL;
  END;
END$$;
RESET SESSION AUTHORIZATION;
\echo PASS_EXPIRY_AFTER_UPDATE_DELAY
DO $$BEGIN
 IF (SELECT count(*) FROM public.cano_code_jobs WHERE status='deployed' AND deploy_id='dep-abcdefghijkl' AND finished_at IS NOT NULL) <> 1 OR (SELECT count(*) FROM public.cano_code_jobs WHERE status='ci_verified' AND deploy_id IS NULL) <> 3 THEN RAISE EXCEPTION 'row isolation failed'; END IF;
 IF (SELECT count(*) FROM cano_release_gate.approved_receipt WHERE consumed_at IS NOT NULL) <> 1 THEN RAISE EXCEPTION 'consumption failed'; END IF;
END$$;
\echo PASS_ONE_ROW_ONE_RECEIPT
ROLLBACK;
\echo FINALIZER_GATE_PASS


