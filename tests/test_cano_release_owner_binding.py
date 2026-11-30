import unittest
from core.cano_release_owner_binding import read_release_owner_binding

OWNER = 'oidc_' + 'a'*64
JOB = '11111111-1111-4111-8111-111111111111'
ENV = {'CANO_OWNER_PROOF_MODE':'required','CANO_OWNER_PROOF_KEYS_JSON':'{"agent_task_app":"'+'ab'*32+'"}'}

class Cursor:
    def __init__(self, *, verified=True, role='agent_task_app', row=True):
        self.verified, self.role, self.row = verified, role, row
        self.calls=[]
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, sql, args=None): self.calls.append((sql,args))
    def fetchone(self):
        sql, args = self.calls[-1]
        if 'session_user' in sql: return (self.role,self.role,False,False)
        if 'pg_current_xact_id' in sql: return (self.role,'123','456')
        if 'verified_owner()' in sql: return (self.verified,)
        if 'FROM public.cano_code_jobs' in sql:
            assert args == (JOB,OWNER)
            return (JOB,'ci_verified',1,'cano/owner-job-'+JOB,'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/1129','a'*40,'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/123',None,None) if self.row else None
        raise AssertionError(sql)
class Connection:
    def __init__(self,c): self.c=c; self.rolled=False; self.closed=False
    def cursor(self): return self.c
    def rollback(self): self.rolled=True
    def close(self): self.closed=True

class OwnerBindingTests(unittest.TestCase):
    def run_probe(self,c,env=ENV,owner=OWNER):
        db=Connection(c)
        result=read_release_owner_binding('postgresql://example.invalid/db',owner,JOB,environment=env,connect=lambda *a,**kw:db)
        return result,db
    def test_authenticated_signed_owner_job_returns_only_release_metadata(self):
        c=Cursor(); result,db=self.run_probe(c)
        self.assertIsNotNone(result)
        self.assertEqual(result['id'],JOB)
        self.assertEqual(result['status'],'ci_verified')
        self.assertNotIn('owner_key',result)
        self.assertNotIn('goal',result)
        self.assertTrue(db.rolled and db.closed)
        self.assertTrue(any('cano.owner_proof' in sql for sql,_ in c.calls))
    def test_wrong_role_or_unverified_owner_does_not_read_job(self):
        for c in (Cursor(role='assistant_owner'),Cursor(verified=False)):
            result,db=self.run_probe(c)
            self.assertIsNone(result)
            self.assertFalse(any('FROM public.cano_code_jobs' in sql for sql,_ in c.calls))
            self.assertTrue(db.rolled and db.closed)
    def test_missing_owner_job_returns_none(self):
        result,db=self.run_probe(Cursor(row=False))
        self.assertIsNone(result)
        self.assertTrue(db.rolled and db.closed)
    def test_off_mode_never_connects(self):
        self.assertIsNone(read_release_owner_binding('postgresql://example.invalid/db',OWNER,JOB,environment={},connect=lambda *a,**kw:self.fail('must not connect')))
    def test_non_oidc_owner_never_connects(self):
        self.assertIsNone(read_release_owner_binding('postgresql://example.invalid/db','anonymous',JOB,environment=ENV,connect=lambda *a,**kw:self.fail('must not connect')))
