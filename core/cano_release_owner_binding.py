"""Read-only release review input from an authenticated CANO owner session.

Never grants approval, inserts a receipt, or executes the release gate.
Only call with an owner resolved by the server-side authentication gate.
"""
import os
import re
from uuid import UUID
from core.postgres_owner_proof import set_owner_context

_FIELDS = ('id', 'status', 'attempts', 'branch_name', 'pr_url', 'commit_sha',
           'ci_run_url', 'deploy_id', 'finished_at')


def read_release_owner_binding(database_url, owner_key, job_id, *, environment=None, connect=None):
    env = os.environ if environment is None else environment
    if (env.get('CANO_OWNER_PROOF_MODE') != 'required'
            or not isinstance(owner_key, str)
            or not re.fullmatch(r'oidc_[0-9a-f]{64}', owner_key)
            or not isinstance(database_url, str)
            or not database_url.startswith(('postgresql://', 'postgres://'))):
        return None
    try:
        if not isinstance(job_id, str) or str(UUID(job_id)) != job_id:
            return None
    except ValueError:
        return None
    conn = None
    try:
        if connect is None:
            import psycopg
            connect = psycopg.connect
        conn = connect(database_url, connect_timeout=8)
        with conn.cursor() as cur:
            cur.execute('SELECT current_user::text, session_user::text, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user')
            if cur.fetchone() != ('agent_task_app', 'agent_task_app', False, False):
                return None
            set_owner_context(cur, owner_key, environment=env)
            cur.execute('SELECT cano_context_proof.verified_owner() = %s', (owner_key,))
            if cur.fetchone() != (True,):
                return None
            cur.execute('''SELECT id::text,status,attempts,branch_name,pr_url,commit_sha,ci_run_url,deploy_id,finished_at
                FROM public.cano_code_jobs WHERE id=%s::uuid AND owner_key=%s
                AND status='ci_verified' AND attempts=1 AND deploy_id IS NULL AND finished_at IS NULL''',
                (job_id, owner_key))
            row = cur.fetchone()
            if not row or len(row) != len(_FIELDS) or row[0] != job_id:
                return None
            return dict(zip(_FIELDS, row))
    except Exception:
        # Do not surface connection strings, signatures, owner IDs or errors.
        return None
    finally:
        if conn is not None:
            try:
                conn.rollback()
            finally:
                conn.close()
