-- Review candidate, NOT an automatically applied migration.
-- Provision these three distinct roles separately under reviewed DBA authority.
-- The reviewer must bind a fresh #1139 receipt to the authenticated owner;
-- the executor may only invoke the gate. Neither role gets queue writes.
DO $install$
BEGIN
 IF (SELECT count(*) FROM pg_roles WHERE rolname IN ('cano_release_finalizer_owner','cano_release_finalizer_exec','cano_release_receipt_reviewer')) <> 3
 OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('cano_release_finalizer_owner','cano_release_finalizer_exec','cano_release_receipt_reviewer') AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication OR (rolname='cano_release_finalizer_owner' AND rolcanlogin)))
 OR EXISTS (
   SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid IN (m.roleid,m.member)
   WHERE r.rolname IN ('cano_release_finalizer_owner','cano_release_finalizer_exec','cano_release_receipt_reviewer')
   AND NOT (m.roleid=r.oid AND m.member=(SELECT oid FROM pg_roles WHERE rolname=current_user)
     AND m.admin_option AND NOT m.inherit_option AND NOT m.set_option)
 )
 OR NOT EXISTS (SELECT 1 FROM pg_class WHERE oid='public.cano_code_jobs'::regclass AND relrowsecurity AND relowner NOT IN (SELECT oid FROM pg_roles WHERE rolname IN ('cano_release_finalizer_owner','cano_release_finalizer_exec','cano_release_receipt_reviewer')))
 OR EXISTS (SELECT 1 FROM pg_roles r WHERE r.rolname IN ('cano_release_finalizer_owner','cano_release_finalizer_exec','cano_release_receipt_reviewer') AND (has_any_column_privilege(r.oid,'public.cano_code_jobs','SELECT,INSERT,UPDATE,REFERENCES') OR has_table_privilege(r.oid,'public.cano_code_jobs','DELETE,TRUNCATE,TRIGGER')))
 THEN RAISE EXCEPTION 'Release gate role preflight failed'; END IF;
-- The queue owner may retain only PostgreSQL's bootstrap ADMIN-only
-- membership; require separate reviewed installation, not runtime delegation.
IF NOT EXISTS (SELECT 1 FROM pg_class WHERE oid='public.cano_code_jobs'::regclass AND relowner=(SELECT oid FROM pg_roles WHERE rolname=current_user)) THEN
 RAISE EXCEPTION 'Installer must be queue owner';
END IF;
CREATE SCHEMA cano_release_gate;
REVOKE ALL ON SCHEMA cano_release_gate FROM PUBLIC;
CREATE TABLE cano_release_gate.approved_receipt (
 job_id uuid PRIMARY KEY,
 owner_key text NOT NULL CHECK (owner_key ~ '^oidc_[0-9a-f]{64}$'),
 pr_url text NOT NULL CHECK (pr_url ~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/pull/[1-9][0-9]*$'),
 head_sha text NOT NULL CHECK (head_sha ~ '^[0-9a-f]{40}$'),
 ci_url text NOT NULL CHECK (ci_url ~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/[1-9][0-9]*$'),
 deploy_id text NOT NULL CHECK (deploy_id ~ '^dep-[a-z0-9]{12,32}$'),
 deploy_finished_at timestamptz NOT NULL,
 approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 consumed_at timestamptz,
 CHECK (deploy_finished_at <= approved_at AND expires_at <= approved_at + interval '10 minutes')
);
REVOKE ALL ON cano_release_gate.approved_receipt FROM PUBLIC;
GRANT USAGE ON SCHEMA cano_release_gate TO cano_release_finalizer_owner,cano_release_finalizer_exec,cano_release_receipt_reviewer;
GRANT INSERT(job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,deploy_finished_at,expires_at) ON cano_release_gate.approved_receipt TO cano_release_receipt_reviewer;
GRANT SELECT ON cano_release_gate.approved_receipt TO cano_release_finalizer_owner;
GRANT UPDATE(consumed_at) ON cano_release_gate.approved_receipt TO cano_release_finalizer_owner;
GRANT USAGE ON SCHEMA public TO cano_release_finalizer_owner;
GRANT SELECT(id,owner_key,status,attempts,branch_name,pr_url,commit_sha,ci_run_url,deploy_id,finished_at,started_at) ON public.cano_code_jobs TO cano_release_finalizer_owner;
GRANT UPDATE(status,deploy_id,finished_at,updated_at) ON public.cano_code_jobs TO cano_release_finalizer_owner;
CREATE POLICY cano_release_finalizer_select ON public.cano_code_jobs FOR SELECT TO cano_release_finalizer_owner USING (
 EXISTS (SELECT 1 FROM cano_release_gate.approved_receipt a WHERE a.job_id=id AND a.owner_key=public.cano_code_jobs.owner_key AND a.consumed_at IS NULL AND a.expires_at>statement_timestamp())
);
CREATE POLICY cano_release_finalizer_update ON public.cano_code_jobs FOR UPDATE TO cano_release_finalizer_owner USING (
 status='ci_verified' AND attempts=1 AND deploy_id IS NULL AND finished_at IS NULL AND EXISTS (SELECT 1 FROM cano_release_gate.approved_receipt a WHERE a.job_id=id AND a.owner_key=public.cano_code_jobs.owner_key AND a.consumed_at IS NULL AND a.expires_at>statement_timestamp())
) WITH CHECK (
 status='deployed' AND attempts=1 AND EXISTS (SELECT 1 FROM cano_release_gate.approved_receipt a WHERE a.job_id=id AND a.owner_key=public.cano_code_jobs.owner_key AND a.consumed_at IS NULL AND a.expires_at>statement_timestamp() AND a.deploy_id=public.cano_code_jobs.deploy_id AND a.deploy_finished_at=public.cano_code_jobs.finished_at)
);
CREATE FUNCTION cano_release_gate.finalize(p_job_id uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE a cano_release_gate.approved_receipt%ROWTYPE; changed integer;
BEGIN
 IF session_user <> 'cano_release_finalizer_exec' THEN RAISE EXCEPTION 'Dedicated finalizer login required' USING ERRCODE='42501'; END IF;
 SELECT * INTO a FROM cano_release_gate.approved_receipt
 WHERE job_id=p_job_id AND consumed_at IS NULL AND expires_at>clock_timestamp() FOR UPDATE;
 IF NOT FOUND THEN RETURN false; END IF;
 UPDATE public.cano_code_jobs j SET status='deployed',deploy_id=a.deploy_id,finished_at=a.deploy_finished_at,updated_at=clock_timestamp()
 WHERE j.id=p_job_id AND j.owner_key=a.owner_key AND j.status='ci_verified' AND j.attempts=1
 AND j.branch_name='cano/owner-job-'||p_job_id::text AND j.pr_url=a.pr_url AND j.commit_sha=a.head_sha AND j.ci_run_url=a.ci_url
 AND j.deploy_id IS NULL AND j.finished_at IS NULL AND j.started_at<=a.deploy_finished_at AND a.expires_at>clock_timestamp();
 GET DIAGNOSTICS changed=ROW_COUNT;
 IF changed<>1 THEN RETURN false; END IF;
 UPDATE cano_release_gate.approved_receipt SET consumed_at=clock_timestamp() WHERE job_id=p_job_id AND consumed_at IS NULL AND expires_at>clock_timestamp();
 GET DIAGNOSTICS changed=ROW_COUNT;
 IF changed<>1 THEN RAISE EXCEPTION 'Release approval expired or consumption failed' USING ERRCODE='P0002'; END IF;
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION cano_release_gate.finalize(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cano_release_gate.finalize(uuid) TO cano_release_finalizer_exec;
-- Ownership transfer by a non-superuser requires SET and schema CREATE.
-- Temporary privileges exist only inside this atomic installation statement.
IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user) THEN
 IF NOT EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid='cano_release_finalizer_owner'::regrole AND member=(SELECT oid FROM pg_roles WHERE rolname=current_user) AND admin_option AND NOT inherit_option AND NOT set_option) THEN
  RAISE EXCEPTION 'Authorized role administrator required';
 END IF;
 EXECUTE format('GRANT cano_release_finalizer_owner TO %I WITH SET TRUE, INHERIT FALSE',current_user);
 GRANT CREATE ON SCHEMA cano_release_gate TO cano_release_finalizer_owner;
 ALTER FUNCTION cano_release_gate.finalize(uuid) OWNER TO cano_release_finalizer_owner;
 REVOKE CREATE ON SCHEMA cano_release_gate FROM cano_release_finalizer_owner;
 EXECUTE format('REVOKE SET OPTION FOR cano_release_finalizer_owner FROM %I',current_user);
 IF pg_has_role(current_user,'cano_release_finalizer_owner','SET') OR pg_has_role(current_user,'cano_release_finalizer_owner','USAGE') OR has_schema_privilege('cano_release_finalizer_owner','cano_release_gate','CREATE') THEN
  RAISE EXCEPTION 'Temporary installation privileges remain';
 END IF;
ELSE
 ALTER FUNCTION cano_release_gate.finalize(uuid) OWNER TO cano_release_finalizer_owner;
END IF;

END $install$;


