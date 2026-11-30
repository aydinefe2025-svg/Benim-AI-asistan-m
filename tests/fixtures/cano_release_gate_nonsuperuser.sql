\set ON_ERROR_STOP on
SELECT (current_database()='cano_finalize_recheck' AND current_user='fixture_admin' AND inet_server_addr()='127.0.0.1'::inet AND to_regclass('public.cano_code_jobs') IS NULL AND to_regnamespace('cano_release_gate') IS NULL) AS fixture_ok \gset
\if :fixture_ok
\else
SELECT 1/0;
\endif
BEGIN;
CREATE ROLE fixture_install_dba NOLOGIN CREATEROLE NOBYPASSRLS;
GRANT CREATE ON DATABASE cano_finalize_recheck TO fixture_install_dba;
GRANT USAGE, CREATE ON SCHEMA public TO fixture_install_dba;
SET SESSION AUTHORIZATION fixture_install_dba;
CREATE ROLE cano_release_finalizer_owner NOLOGIN NOBYPASSRLS;
CREATE ROLE cano_release_finalizer_exec NOLOGIN NOBYPASSRLS;
CREATE ROLE cano_release_receipt_reviewer NOLOGIN NOBYPASSRLS;
CREATE TABLE public.cano_code_jobs(id uuid PRIMARY KEY,owner_key text NOT NULL,status text NOT NULL,attempts smallint NOT NULL,branch_name text,pr_url text,commit_sha text,ci_run_url text,deploy_id text,finished_at timestamptz,started_at timestamptz,updated_at timestamptz);
ALTER TABLE public.cano_code_jobs ENABLE ROW LEVEL SECURITY;
\ir ../../scripts/cano_release_gate_candidate.sql
SELECT pg_get_userbyid(proowner)='cano_release_finalizer_owner' AS owner_ok, NOT pg_has_role(current_user,'cano_release_finalizer_owner','SET') AS no_set, NOT pg_has_role(current_user,'cano_release_finalizer_owner','USAGE') AS no_inherit, NOT has_schema_privilege('cano_release_finalizer_owner','cano_release_gate','CREATE') AS no_create FROM pg_proc WHERE oid='cano_release_gate.finalize(uuid)'::regprocedure \gset
\if :owner_ok
\else
SELECT 1/0;
\endif
\if :no_set
\else
SELECT 1/0;
\endif
\if :no_inherit
\else
SELECT 1/0;
\endif
\if :no_create
\else
SELECT 1/0;
\endif
SELECT NOT has_function_privilege('cano_release_receipt_reviewer','cano_release_gate.finalize(uuid)','EXECUTE') AS reviewer_denied, has_function_privilege('cano_release_finalizer_exec','cano_release_gate.finalize(uuid)','EXECUTE') AS executor_allowed, NOT EXISTS(SELECT 1 FROM pg_proc p, LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE p.oid='cano_release_gate.finalize(uuid)'::regprocedure AND a.grantee=0 AND a.privilege_type='EXECUTE') AS public_denied \gset
\if :reviewer_denied
\else
SELECT 1/0;
\endif
\if :executor_allowed
\else
SELECT 1/0;
\endif
\if :public_denied
\else
SELECT 1/0;
\endif
\echo PASS_NON_SUPERUSER_INSTALL_AND_REVOKE
RESET SESSION AUTHORIZATION;
ROLLBACK;
