-- Apply once as assistant_owner after the corresponding reviewed code release.
-- No role grants are broadened: the existing reviewer and execute-only logins
-- receive EXECUTE on this narrowly scoped, owner-bound receipt transition.

CREATE OR REPLACE FUNCTION cano_release_gate.approve_autodev_receipt(
    p_job_id uuid,
    p_owner_key text,
    p_branch_name text,
    p_pr_url text,
    p_head_sha text,
    p_ci_url text,
    p_deploy_id text,
    p_deploy_finished_at timestamptz
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'pg_catalog'
AS $function$
DECLARE
    j public.cano_code_jobs%ROWTYPE;
    a cano_release_gate.approved_receipt%ROWTYPE;
    canonical_branch text;
BEGIN
    IF session_user <> 'cano_release_receipt_reviewer' THEN
        RAISE EXCEPTION 'Dedicated reviewer login required'
            USING ERRCODE = '42501';
    END IF;
    IF p_job_id IS NULL
       OR p_owner_key IS NULL
       OR p_owner_key !~ '^oidc_[0-9a-f]{64}$'
       OR p_branch_name IS NULL
       OR p_pr_url IS NULL
       OR p_head_sha IS NULL
       OR p_ci_url IS NULL
       OR p_deploy_id IS NULL
       OR p_deploy_finished_at IS NULL THEN
        RETURN false;
    END IF;

    canonical_branch := 'cano-autodev-' || replace(p_job_id::text, '-', '');
    IF p_branch_name <> canonical_branch
       OR p_pr_url !~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/pull/[1-9][0-9]*$'
       OR p_head_sha !~ '^[0-9a-f]{40}$'
       OR p_ci_url !~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/[1-9][0-9]*$'
       OR p_deploy_id !~ '^dep-[a-z0-9]{12,32}$'
       OR p_deploy_finished_at > clock_timestamp() THEN
        RETURN false;
    END IF;

    SELECT * INTO j
    FROM public.cano_code_jobs
    WHERE id = p_job_id
      AND owner_key = p_owner_key
    FOR UPDATE;
    IF NOT FOUND
       OR j.attempts <> 1
       OR j.deploy_id IS NOT NULL
       OR j.finished_at IS NOT NULL
       OR j.started_at IS NULL
       OR p_deploy_finished_at < j.started_at THEN
        RETURN false;
    END IF;

    IF j.status = 'running' THEN
        IF j.branch_name IS NOT NULL OR j.pr_url IS NOT NULL
           OR j.commit_sha IS NOT NULL OR j.ci_run_url IS NOT NULL THEN
            RETURN false;
        END IF;
    ELSIF j.status = 'pr_open' THEN
        IF j.branch_name IS DISTINCT FROM p_branch_name
           OR j.pr_url IS DISTINCT FROM p_pr_url
           OR j.commit_sha IS DISTINCT FROM p_head_sha
           OR j.ci_run_url IS NOT NULL THEN
            RETURN false;
        END IF;
    ELSIF j.status = 'ci_verified' THEN
        -- A delayed execute environment may outlive the short receipt.
        -- Renew only from fresh provider evidence for the exact same job,
        -- owner, PR, commit and CI, and only after the old receipt expired.
        IF j.branch_name IS DISTINCT FROM p_branch_name
           OR j.pr_url IS DISTINCT FROM p_pr_url
           OR j.commit_sha IS DISTINCT FROM p_head_sha
           OR j.ci_run_url IS DISTINCT FROM p_ci_url THEN
            RETURN false;
        END IF;
        SELECT * INTO a
        FROM cano_release_gate.approved_receipt
        WHERE job_id = p_job_id AND owner_key = p_owner_key
        FOR UPDATE;
        IF NOT FOUND OR a.consumed_at IS NOT NULL
           OR a.expires_at > clock_timestamp()
           OR a.pr_url <> p_pr_url OR a.head_sha <> p_head_sha
           OR a.ci_url <> p_ci_url THEN
            RETURN false;
        END IF;
        UPDATE cano_release_gate.approved_receipt
        SET deploy_id = p_deploy_id,
            deploy_finished_at = p_deploy_finished_at,
            approved_at = clock_timestamp(),
            expires_at = clock_timestamp() + interval '5 minutes'
        WHERE job_id = p_job_id AND owner_key = p_owner_key
          AND consumed_at IS NULL AND expires_at <= clock_timestamp();
        RETURN FOUND;
    ELSE
        RETURN false;
    END IF;

    UPDATE public.cano_code_jobs
    SET status = 'ci_verified',
        branch_name = p_branch_name,
        pr_url = p_pr_url,
        commit_sha = p_head_sha,
        ci_run_url = p_ci_url,
        updated_at = clock_timestamp()
    WHERE id = p_job_id
      AND owner_key = p_owner_key;

    INSERT INTO cano_release_gate.approved_receipt(
        job_id, owner_key, pr_url, head_sha, ci_url, deploy_id,
        deploy_finished_at, approved_at, expires_at
    ) VALUES (
        p_job_id, p_owner_key, p_pr_url, p_head_sha, p_ci_url, p_deploy_id,
        p_deploy_finished_at, clock_timestamp(), clock_timestamp() + interval '5 minutes'
    );
    RETURN true;
EXCEPTION WHEN unique_violation THEN
    RETURN false;
END
$function$;

REVOKE ALL ON FUNCTION cano_release_gate.approve_autodev_receipt(
    uuid, text, text, text, text, text, text, timestamptz
) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cano_release_gate.approve_autodev_receipt(
    uuid, text, text, text, text, text, text, timestamptz
) TO cano_release_receipt_reviewer;

-- The previous candidate allowed direct receipt insertion. Once the
-- checked approval function exists, remove both table and legacy column
-- INSERT grants so the reviewer cannot bypass that function.
REVOKE INSERT ON cano_release_gate.approved_receipt
FROM cano_release_receipt_reviewer;
REVOKE INSERT(job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,
              deploy_finished_at,expires_at)
ON cano_release_gate.approved_receipt FROM cano_release_receipt_reviewer;

-- Replace the existing finalizer only inside the same transaction as
-- this entire migration. Restore its owner's SET/CREATE privileges temporarily.
DO $ownership_begin$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_auth_members
        WHERE roleid = 'cano_release_finalizer_owner'::regrole
          AND member = (SELECT oid FROM pg_roles WHERE rolname = current_user)
          AND admin_option AND NOT inherit_option AND NOT set_option
    ) THEN
        RAISE EXCEPTION 'Authorized finalizer owner administration required';
    END IF;
    EXECUTE format(
        'GRANT cano_release_finalizer_owner TO %I WITH SET TRUE, INHERIT FALSE',
        current_user
    );
    GRANT CREATE ON SCHEMA cano_release_gate TO cano_release_finalizer_owner;
END
$ownership_begin$;

-- Create/replace under the function's existing owner. The transaction
-- is rolled back if any later assertion or cleanup fails.
SET LOCAL ROLE cano_release_finalizer_owner;

-- Preserve the Cycle6 branch contract and admit only the deterministic
-- owner-bound autodev branch for receipts approved by the function above.
CREATE OR REPLACE FUNCTION cano_release_gate.finalize(p_job_id uuid)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'pg_catalog'
AS $function$
DECLARE
    a cano_release_gate.approved_receipt%ROWTYPE;
    changed integer;
BEGIN
    IF session_user <> 'cano_release_finalizer_exec' THEN
        RAISE EXCEPTION 'Dedicated finalizer login required'
            USING ERRCODE = '42501';
    END IF;
    SELECT * INTO a
    FROM cano_release_gate.approved_receipt
    WHERE job_id = p_job_id
      AND consumed_at IS NULL
      AND expires_at > clock_timestamp()
    FOR UPDATE;
    IF NOT FOUND THEN
        RETURN false;
    END IF;

    UPDATE public.cano_code_jobs j
    SET status = 'deployed',
        deploy_id = a.deploy_id,
        finished_at = a.deploy_finished_at,
        updated_at = clock_timestamp()
    WHERE j.id = p_job_id
      AND j.owner_key = a.owner_key
      AND j.status = 'ci_verified'
      AND j.attempts = 1
      AND (j.branch_name = 'cano/owner-job-' || p_job_id::text
           OR j.branch_name = 'cano-autodev-' || replace(p_job_id::text, '-', ''))
      AND j.pr_url = a.pr_url
      AND j.commit_sha = a.head_sha
      AND j.ci_run_url = a.ci_url
      AND j.deploy_id IS NULL
      AND j.finished_at IS NULL
      AND j.started_at <= a.deploy_finished_at
      AND a.expires_at > clock_timestamp();
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed <> 1 THEN
        RETURN false;
    END IF;

    UPDATE cano_release_gate.approved_receipt
    SET consumed_at = clock_timestamp()
    WHERE job_id = p_job_id
      AND consumed_at IS NULL
      AND expires_at > clock_timestamp();
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed <> 1 THEN
        RAISE EXCEPTION 'Release approval expired or consumption failed'
            USING ERRCODE = 'P0002';
    END IF;
    RETURN true;
END
$function$;

REVOKE ALL ON FUNCTION cano_release_gate.finalize(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cano_release_gate.finalize(uuid)
TO cano_release_finalizer_exec;
RESET ROLE;

-- The whole file must be applied as one transaction. Restore the
-- prior dedicated owner and remove all temporary installer privileges.
REVOKE CREATE ON SCHEMA cano_release_gate FROM cano_release_finalizer_owner;
DO $ownership_end$
BEGIN
    EXECUTE format(
        'REVOKE SET OPTION FOR cano_release_finalizer_owner FROM %I',
        current_user
    );
    IF pg_has_role(current_user, 'cano_release_finalizer_owner', 'SET')
       OR pg_has_role(current_user, 'cano_release_finalizer_owner', 'USAGE')
       OR has_schema_privilege('cano_release_finalizer_owner',
                               'cano_release_gate', 'CREATE') THEN
        RAISE EXCEPTION 'Temporary installation privileges remain';
    END IF;
END
$ownership_end$;
