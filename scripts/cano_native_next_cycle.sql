-- Reviewed installation only, as the existing trusted database owner.
-- No production execution in this change. No INSERT grant to the worker.
-- A separate scheduler opt-in is required before the worker calls this RPC.
CREATE SCHEMA cano_native_queue;
REVOKE ALL ON SCHEMA cano_native_queue FROM PUBLIC;

CREATE FUNCTION cano_native_queue.enqueue_next_cycle(p_owner_key text)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO pg_catalog
AS $function$
DECLARE
    canonical CONSTANT text := 'CANO web uygulamasında doğrulanabilir bir yazılım iyileştirmesi yap: mevcut kod, test ve son gerçek hata kanıtını incele; tek bir küçük kullanıcı sorunu için başarısız RED testi oluştur, en dar kod düzeltmesini uygula, GREEN ve regresyon testlerini çalıştır. GitHub PR/CI makbuzu oluştur; güvenlik kapıları geçmeden birleştirme veya Render yayını yapma. Aynı görevi kopyalama; sırları, kullanıcı verisini, onaylı dersleri ve model ağırlıklarını izinsiz değiştirme. Ölçülebilir fark yoksa başarı iddiası yerine gerekçeli engel kaydet.';
    suffix CONSTANT text := ': Önceki tamamlanan düzeltmeyi tekrarlama; yeni doğrulanabilir hata ve bağımsız test seç.';
    previous public.cano_code_jobs%ROWTYPE;
    number_match text[];
    prior_number integer;
    next_goal text;
    prior_base text;
    digest text;
    inserted integer;
BEGIN
    -- The session login must be the already provisioned, owner-bound worker.
    -- A caller-supplied owner is never authorization: match the exact
    -- existing server-side SELECT policy, and reject role escalation.
    IF session_user <> 'cano_autodev_worker'
       OR p_owner_key IS NULL OR p_owner_key !~ '^oidc_[0-9a-f]{64}$'
       OR NOT EXISTS (
           SELECT 1 FROM pg_catalog.pg_roles
           WHERE rolname = session_user AND NOT rolsuper AND NOT rolbypassrls
       )
       OR EXISTS (
           SELECT 1 FROM pg_catalog.pg_auth_members
           WHERE member = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = session_user)
       )
       OR NOT EXISTS (
           SELECT 1 FROM pg_catalog.pg_class
           WHERE oid = 'public.cano_code_jobs'::regclass AND relrowsecurity
       )
       OR NOT EXISTS (
           SELECT 1 FROM pg_catalog.pg_policies
           WHERE schemaname = 'public' AND tablename = 'cano_code_jobs'
             AND policyname = 'cano_autodev_worker_select'
             AND cmd = 'SELECT' AND permissive = 'PERMISSIVE'
             AND roles = ARRAY['cano_autodev_worker']::name[]
             AND qual = format('(owner_key = %L::text)', p_owner_key)
             AND with_check IS NULL
       ) THEN
        RAISE EXCEPTION 'Dedicated owner-bound worker required' USING ERRCODE = '42501';
    END IF;
    -- The exact same transaction lock used by the web queue and worker.
    PERFORM pg_advisory_xact_lock(hashtext('cano-code:' || p_owner_key)::bigint);
    IF EXISTS (
        SELECT 1 FROM public.cano_code_jobs
        WHERE owner_key = p_owner_key
          AND status IN ('queued','running','pr_open','ci_verified')
    ) THEN
        RETURN false;
    END IF;
    SELECT * INTO previous
    FROM public.cano_code_jobs
    WHERE owner_key = p_owner_key AND left(goal, length(canonical)) = canonical
    ORDER BY created_at DESC, id DESC LIMIT 1;
    IF NOT FOUND OR previous.status IS DISTINCT FROM 'deployed'
       OR previous.attempts IS DISTINCT FROM 1
       OR previous.created_at IS NULL OR previous.started_at IS NULL
       OR previous.finished_at IS NULL
       OR previous.started_at < previous.created_at
       OR previous.finished_at < previous.started_at
       OR previous.finished_at > clock_timestamp() - interval '30 minutes'
       OR previous.branch_name IS DISTINCT FROM
           ('cano-autodev-' || replace(previous.id::text, '-', ''))
       OR NOT coalesce(previous.commit_sha ~ '^[0-9a-f]{40}$', false)
       OR NOT coalesce(previous.pr_url ~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/pull/[1-9][0-9]*$', false)
       OR NOT coalesce(previous.ci_run_url ~ '^https://github[.]com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/[1-9][0-9]*$', false)
       OR NOT coalesce(previous.deploy_id ~ '^dep-[a-z0-9]{12,32}$', false)
       OR previous.reason_code IS NOT NULL THEN
        RETURN false;
    END IF;
    -- Require the separately approved and consumed finalizer witness.
    IF NOT EXISTS (
        SELECT 1 FROM cano_release_gate.approved_receipt AS a
        WHERE a.job_id = previous.id AND a.owner_key = p_owner_key
          AND a.pr_url = previous.pr_url AND a.head_sha = previous.commit_sha
          AND a.ci_url = previous.ci_run_url AND a.deploy_id = previous.deploy_id
          AND a.deploy_finished_at = previous.finished_at
          AND a.approved_at >= previous.finished_at
          AND a.consumed_at BETWEEN a.approved_at AND a.expires_at
          AND a.consumed_at <= clock_timestamp()
    ) THEN RETURN false; END IF;
    IF previous.goal = canonical THEN
        prior_number := 1;
    ELSE
        number_match := regexp_match(substring(previous.goal FROM length(canonical)+1),
                                     '^' || chr(10) || 'Döngü ([1-9][0-9]{0,8})');
        IF number_match IS NULL THEN RETURN false; END IF;
        prior_number := number_match[1]::integer;
        prior_base := canonical || chr(10) || 'Döngü ' || prior_number::text || suffix;
        IF previous.goal NOT IN (prior_base, prior_base || chr(10) || 'Onarım denemesi: 1') THEN
            RETURN false;
        END IF;
    END IF;
    IF prior_number >= 999999999 THEN RETURN false; END IF;
    next_goal := canonical || chr(10) || 'Döngü ' || (prior_number+1)::text || suffix;
    -- Fixed canonical alphabet only. Match core.cano_code_jobs._normalize
    -- for this exact generated Turkish/ASCII text; no arbitrary goal input.
    digest := encode(sha256(convert_to(translate(next_goal,
       'ABCDEFGHIJKLMNOPQRSTUVWXYZÇĞİÖŞÜçğıöşü',
       'abcdefghijklmnopqrstuvwxyzcgiosucgiosu'), 'UTF8')), 'hex');
    IF char_length(next_goal) > 1200 THEN RETURN false; END IF;
    INSERT INTO public.cano_code_jobs(owner_key, goal_hash, goal)
    VALUES (p_owner_key, digest, next_goal)
    ON CONFLICT (owner_key, goal_hash) DO NOTHING;
    GET DIAGNOSTICS inserted = ROW_COUNT;
    RETURN inserted = 1;
END
$function$;
REVOKE ALL ON FUNCTION cano_native_queue.enqueue_next_cycle(text) FROM PUBLIC;
GRANT USAGE ON SCHEMA cano_native_queue TO cano_autodev_worker;
GRANT EXECUTE ON FUNCTION cano_native_queue.enqueue_next_cycle(text) TO cano_autodev_worker;
