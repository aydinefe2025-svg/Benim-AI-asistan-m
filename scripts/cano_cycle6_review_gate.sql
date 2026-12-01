BEGIN;
-- Narrow reviewer bridge for the single verified Cycle6 job.
-- Additive and idempotent. The reviewer never receives owner_key or queue access.
CREATE OR REPLACE FUNCTION cano_release_gate.approve_cycle6_receipt(
 p_pr_url text,
 p_head_sha text,
 p_ci_url text,
 p_deploy_id text,
 p_deploy_finished_at timestamptz
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path=pg_catalog
AS $$
DECLARE j public.cano_code_jobs%ROWTYPE;
BEGIN
 IF session_user <> 'cano_release_receipt_reviewer' THEN
   RAISE EXCEPTION 'Dedicated reviewer login required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO j FROM public.cano_code_jobs
 WHERE id='5b774f2b-fc69-4a1b-aad2-6640df578360'::uuid
 FOR UPDATE;
 IF NOT FOUND
    OR p_pr_url IS NULL OR p_head_sha IS NULL OR p_ci_url IS NULL
    OR p_deploy_id IS NULL OR p_deploy_finished_at IS NULL
    OR j.status <> 'ci_verified' OR j.attempts <> 1
    OR j.deploy_id IS NOT NULL OR j.finished_at IS NOT NULL
    OR j.branch_name <> 'cano/owner-job-'||j.id::text
    OR j.pr_url <> p_pr_url
    OR j.commit_sha <> p_head_sha
    OR j.ci_run_url <> p_ci_url
    OR p_deploy_id !~ '^dep-[a-z0-9]{12,32}$'
    OR p_deploy_finished_at < j.started_at
    OR p_deploy_finished_at > clock_timestamp()
 THEN
   RETURN false;
 END IF;
 INSERT INTO cano_release_gate.approved_receipt(
   job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,
   deploy_finished_at,expires_at
 ) VALUES (
   j.id,j.owner_key,j.pr_url,j.commit_sha,j.ci_run_url,p_deploy_id,
   p_deploy_finished_at,clock_timestamp()+interval '5 minutes'
 );
 RETURN true;
EXCEPTION WHEN unique_violation THEN
 RETURN false;
END
$$;
REVOKE ALL ON FUNCTION cano_release_gate.approve_cycle6_receipt(text,text,text,text,timestamptz) FROM PUBLIC;
REVOKE INSERT(job_id,owner_key,pr_url,head_sha,ci_url,deploy_id,deploy_finished_at,expires_at)
 ON cano_release_gate.approved_receipt FROM cano_release_receipt_reviewer;
GRANT EXECUTE ON FUNCTION cano_release_gate.approve_cycle6_receipt(text,text,text,text,timestamptz)
 TO cano_release_receipt_reviewer;
COMMIT;
