-- Historical CANO P0 logical recovery integrity audit, recovery database only.
-- The version mapping is deliberate: never reinterpret historical digests.
-- Unknown snapshot IDs fail closed. Protected signing registry: count only.
-- No row payloads or hash values are returned. No writes or view replacement.
-- PASS does not establish current source freshness, independent offsite
-- encryption/key custody, physical restore, or deployment authorization.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
WITH versions(snapshot_id,algorithm) AS (VALUES
('cano-live-20261122-144454z','ordinal'),
('cano-live-20261122-121delta-2021z','comma'),
('cano-live-20261123-123delta-v1','comma'),
('cano-live-20261124-134delta-v1','comma'),
('cano-live-20261125-142delta-v2','comma'),
('cano-live-20261125-142delta-v3','comma'),
('cano-live-20261129-142delta-v4-empty-registry','comma'),
('cano-live-20261129-142delta-v5-job905-finish','comma'),
('cano-live-20261129-143delta-v6-cycle6-queued','comma'),
('cano-live-20261130-v7-cycle6-ci-verified','compact'),
('cano-live-20261201-v8-cycle6-deployed','compact'),
('cano-live-20261201-v9-cycle7-queued','compact'),
('cano-live-20261202-v10-worker-outcomes','compact')),
catalog AS (SELECT snapshot_id,snapshot_state,table_count,row_count FROM recovery.cano_p0_snapshot_catalog),
manifest AS (SELECT snapshot_id,source_table,expected_count,restored_count,source_digest,restored_digest FROM recovery.cano_p0_snapshot_table_checks),
ordinary AS (SELECT snapshot_id,source_table,source_ordinal,row_sha256,row_payload FROM recovery.cano_p0_snapshot_rows WHERE source_table <> 'cano_context_proof.signing_key'),
protected AS (SELECT snapshot_id,source_table,count(*) AS n FROM recovery.cano_p0_snapshot_rows WHERE source_table='cano_context_proof.signing_key' GROUP BY 1,2),
g AS (
 SELECT o.snapshot_id,o.source_table,count(*) n,
 count(*) FILTER (WHERE row_sha256 IS NULL OR row_payload IS NULL OR row_sha256 IS DISTINCT FROM encode(sha256(convert_to(row_payload::text,'UTF8')),'hex')) bad,
 CASE v.algorithm WHEN 'ordinal' THEN encode(sha256(convert_to(string_agg(row_sha256,'' ORDER BY source_ordinal),'UTF8')),'hex')
 WHEN 'comma' THEN encode(sha256(convert_to(string_agg(row_sha256,',' ORDER BY row_sha256),'UTF8')),'hex')
 WHEN 'compact' THEN encode(sha256(convert_to(string_agg(row_sha256,'' ORDER BY row_sha256),'UTF8')),'hex') END digest,
 v.algorithm='ordinal' AND (count(DISTINCT source_ordinal)<>count(*) OR min(source_ordinal) IS DISTINCT FROM 1 OR max(source_ordinal)::bigint IS DISTINCT FROM count(*)) ordinal_error
 FROM ordinary o LEFT JOIN versions v USING(snapshot_id) GROUP BY o.snapshot_id,o.source_table,v.algorithm
 UNION ALL SELECT snapshot_id,source_table,n,0,NULL,false FROM protected
),
checks AS (
 SELECT coalesce(m.snapshot_id,g.snapshot_id) snapshot_id,m.source_table IS NOT NULL known,coalesce(g.n,0) n,coalesce(g.bad,0) bad,
 m.source_table IS NULL OR coalesce(g.n,0) IS DISTINCT FROM m.expected_count::bigint OR m.restored_count IS DISTINCT FROM m.expected_count OR coalesce(g.ordinal_error,false) OR (coalesce(m.source_table,g.source_table)='cano_context_proof.signing_key' AND (coalesce(g.n,0)<>0 OR m.expected_count<>0 OR m.restored_count<>0)) count_error,
 CASE WHEN coalesce(m.source_table,g.source_table)='cano_context_proof.signing_key' THEN false
 ELSE m.source_table IS NULL OR coalesce(g.digest,encode(sha256(''::bytea),'hex')) IS DISTINCT FROM m.source_digest OR m.restored_digest IS DISTINCT FROM m.source_digest END digest_error
 FROM manifest m FULL JOIN g USING(snapshot_id,source_table)
),
totals AS (SELECT snapshot_id,count(*) FILTER(WHERE known) tables,sum(n) rows,sum(bad) bad_rows,count(*) FILTER(WHERE count_error) count_errors,count(*) FILTER(WHERE digest_error) digest_errors FROM checks GROUP BY snapshot_id)
SELECT coalesce(c.snapshot_id,t.snapshot_id) snapshot_id,v.algorithm,t.tables,t.rows,t.bad_rows,t.count_errors,t.digest_errors,
CASE WHEN v.algorithm IS NULL THEN 'UNKNOWN_VERSION'
 WHEN c.snapshot_id IS NULL OR c.snapshot_state IS DISTINCT FROM 'verified' OR t.tables IS DISTINCT FROM c.table_count::bigint OR t.rows IS DISTINCT FROM c.row_count::numeric OR coalesce(t.bad_rows,0)>0 OR coalesce(t.count_errors,0)>0 THEN 'FAIL'
 WHEN coalesce(t.digest_errors,0)>0 THEN 'DIGEST_NOT_VERIFIED' ELSE 'PASS' END status
FROM catalog c FULL JOIN totals t USING(snapshot_id) LEFT JOIN versions v ON v.snapshot_id=coalesce(c.snapshot_id,t.snapshot_id);
COMMIT;
