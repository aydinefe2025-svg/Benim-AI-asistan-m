-- REVIEW CANDIDATE ONLY. Apply atomically only after existing signed owner
-- configuration, backup/restore inventory, review and rollout acceptance.
-- Creates one new append-only application table. Does not alter the signing
-- registry, login roles, existing policies, or existing table privileges.
DO $preflight$
DECLARE verifier oid := to_regprocedure('cano_context_proof.verified_owner()');
BEGIN
    IF to_regclass('public.cano_failure_events') IS NOT NULL THEN
        RAISE EXCEPTION 'Failure journal already exists; inspect separately';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles
                  WHERE rolname='memory_runtime_app' AND rolcanlogin
                    AND NOT rolsuper AND NOT rolbypassrls
                    AND NOT rolcreaterole AND NOT rolcreatedb) THEN
        RAISE EXCEPTION 'Unexpected memory runtime role';
    END IF;
    IF verifier IS NULL OR NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_proc
        WHERE oid=verifier AND prosecdef
          AND proconfig @> ARRAY['search_path=pg_catalog, pg_temp']
    ) OR NOT has_function_privilege('memory_runtime_app',verifier,'EXECUTE')
      OR NOT has_schema_privilege('memory_runtime_app','cano_context_proof','USAGE')
    THEN RAISE EXCEPTION 'Signed owner verifier is not ready'; END IF;
END
$preflight$;
CREATE TABLE public.cano_failure_events (
    owner_key text NOT NULL CHECK (owner_key ~ '^oidc_[0-9a-f]{64}$'),
    event_id text NOT NULL CHECK (event_id ~ '^[A-Za-z0-9_.-]{1,80}$'),
    component text NOT NULL CHECK (component ~ '^[A-Za-z0-9_.-]{1,80}$'),
    reason text NOT NULL CHECK (reason ~ '^[A-Za-z0-9_.-]{1,80}$'),
    PRIMARY KEY(owner_key,event_id)
);
ALTER TABLE public.cano_failure_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cano_failure_events FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.cano_failure_events FROM PUBLIC;
-- Production owner has public-schema default DML grants. Strip only known
-- runtime defaults on this new table; do not change global defaults or siblings.
DO $journal_acl$
DECLARE runtime_role text;
BEGIN
    FOR runtime_role IN
        SELECT rolname FROM pg_catalog.pg_roles
        WHERE rolname IN ('memory_runtime_app','cano_runtime_rw',
                          'cano_snapshot_runtime','organism_lab_runtime')
    LOOP
        EXECUTE format('REVOKE ALL PRIVILEGES ON public.cano_failure_events FROM %I',
                       runtime_role);
    END LOOP;
END
$journal_acl$;
CREATE POLICY cano_failure_owner_read ON public.cano_failure_events
    FOR SELECT TO memory_runtime_app
    USING (owner_key=(SELECT cano_context_proof.verified_owner()));
CREATE POLICY cano_failure_owner_append ON public.cano_failure_events
    FOR INSERT TO memory_runtime_app
    WITH CHECK (owner_key=(SELECT cano_context_proof.verified_owner()));
GRANT SELECT, INSERT ON public.cano_failure_events TO memory_runtime_app;
-- Fail the whole migration if inherited/default ACLs broaden the new table.
DO $verify$
DECLARE relation oid := 'public.cano_failure_events'::regclass;
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_class c
        CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
        WHERE c.oid=relation AND a.grantee<>c.relowner
          AND (a.grantee<>(SELECT oid FROM pg_catalog.pg_roles WHERE rolname='memory_runtime_app')
            OR a.privilege_type NOT IN ('SELECT','INSERT') OR a.is_grantable)
    ) OR has_table_privilege('memory_runtime_app',relation,'UPDATE')
      OR has_table_privilege('memory_runtime_app',relation,'DELETE')
      OR has_table_privilege('memory_runtime_app',relation,'TRUNCATE')
      OR has_table_privilege('memory_runtime_app',relation,'TRIGGER')
      OR pg_has_role('memory_runtime_app',(SELECT relowner FROM pg_catalog.pg_class WHERE oid=relation),'MEMBER')
    THEN RAISE EXCEPTION 'Unexpected failure journal privileges'; END IF;
END
$verify$;
