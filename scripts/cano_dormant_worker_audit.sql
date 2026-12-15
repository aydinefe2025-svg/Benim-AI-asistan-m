-- Read-only audit for the explicitly locked Cycle8 period.
-- PASS is a point-in-time metadata check, not proof of independent review,
-- authenticated acceptance, or permission to start a worker.
-- BLOCKED must not be used to authorize any claim or production change.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH role_state AS (
 SELECT oid, rolcanlogin, rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication AS elevated
 FROM pg_roles WHERE rolname='cano_autodev_worker'
), expected_columns AS (
 SELECT ARRAY['attempts','branch_name','commit_sha','finished_at','pr_url','reason_code','started_at','status','updated_at']::text[] AS names
), observation AS (
 SELECT 'live'::text AS label,
 (r.oid IS NOT NULL) AS role_exists,
 coalesce(r.rolcanlogin,true) AS can_login,
 coalesce(r.elevated,true) AS elevated,
 (SELECT count(*) FROM pg_stat_activity WHERE usename='cano_autodev_worker') AS sessions,
 (SELECT count(*) FROM pg_auth_members WHERE member=r.oid) AS outgoing_memberships,
 (SELECT count(*) FROM pg_auth_members m WHERE m.roleid=r.oid AND
   (m.member IS DISTINCT FROM (SELECT oid FROM pg_roles WHERE rolname='assistant_owner') OR NOT m.admin_option OR m.inherit_option OR m.set_option)) AS unexpected_members,
 coalesce(has_table_privilege(r.oid,'public.cano_code_jobs'::regclass,'UPDATE'),true) AS broad_update,
 coalesce(has_table_privilege(r.oid,'public.cano_code_jobs'::regclass,'INSERT'),true) AS broad_insert,
 coalesce(has_table_privilege(r.oid,'public.cano_code_jobs'::regclass,'DELETE'),true) AS broad_delete,
 coalesce(has_table_privilege(r.oid,'public.cano_code_jobs'::regclass,'TRUNCATE'),true) AS broad_truncate,
 coalesce(has_table_privilege(r.oid,'public.cano_code_jobs'::regclass,'TRIGGER'),true) AS broad_trigger,
 ARRAY(SELECT attname::text FROM pg_attribute a WHERE a.attrelid='public.cano_code_jobs'::regclass AND a.attnum>0 AND NOT a.attisdropped AND has_column_privilege(r.oid,a.attrelid,a.attnum,'UPDATE') ORDER BY attname::text) AS update_columns,
 (SELECT count(*) FROM pg_attribute a WHERE a.attrelid='public.cano_code_jobs'::regclass AND a.attnum>0 AND NOT a.attisdropped AND has_column_privilege(r.oid,a.attrelid,a.attnum,'INSERT')) AS insert_columns,
 coalesce((SELECT relrowsecurity FROM pg_class WHERE oid='public.cano_code_jobs'::regclass),false) AS rls,
 (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
   WHERE left(n.nspname,3)<>'pg_' AND n.nspname<>'information_schema'
     AND has_schema_privilege(r.oid,n.oid,'USAGE')
     AND has_function_privilege(r.oid,p.oid,'EXECUTE')) AS unexpected_functions,
 (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
   WHERE c.relkind='S' AND left(n.nspname,3)<>'pg_' AND n.nspname<>'information_schema'
     AND (has_sequence_privilege(r.oid,c.oid,'USAGE') OR has_sequence_privilege(r.oid,c.oid,'SELECT')
          OR has_sequence_privilege(r.oid,c.oid,'UPDATE'))) AS unexpected_sequences,
 (SELECT count(*) FROM public.cano_code_jobs WHERE status IN ('running','pr_open','ci_verified')) AS active_jobs
 FROM (SELECT 1) anchor LEFT JOIN role_state r ON true
), reasons AS (
 SELECT o.*, array_remove(ARRAY[
 CASE WHEN role_exists IS NOT TRUE THEN 'role_missing' END,
 CASE WHEN can_login IS NOT FALSE THEN 'login_enabled' END,
 CASE WHEN elevated IS NOT FALSE THEN 'elevated_role' END,
 CASE WHEN sessions IS DISTINCT FROM 0::bigint THEN 'active_session' END,
 CASE WHEN outgoing_memberships IS DISTINCT FROM 0::bigint OR unexpected_members IS DISTINCT FROM 0::bigint THEN 'membership_drift' END,
 CASE WHEN broad_update IS NOT FALSE OR broad_insert IS NOT FALSE OR broad_delete IS NOT FALSE OR broad_truncate IS NOT FALSE OR broad_trigger IS NOT FALSE THEN 'broad_dml' END,
 CASE WHEN update_columns IS DISTINCT FROM e.names OR insert_columns IS DISTINCT FROM 0::bigint THEN 'column_acl_drift' END,
 CASE WHEN rls IS NOT TRUE THEN 'rls_disabled' END,
 CASE WHEN unexpected_functions IS DISTINCT FROM 0::bigint THEN 'unexpected_function_access' END,
 CASE WHEN unexpected_sequences IS DISTINCT FROM 0::bigint THEN 'unexpected_sequence_access' END,
 CASE WHEN active_jobs IS DISTINCT FROM 0::bigint THEN 'active_queue' END
 ],NULL) AS blockers FROM observation o CROSS JOIN expected_columns e
) SELECT label, CASE WHEN cardinality(blockers)=0 THEN 'PASS' ELSE 'BLOCKED' END AS status, blockers,
 cardinality(update_columns) AS update_column_count,sessions,active_jobs FROM reasons ORDER BY label;
COMMIT;
