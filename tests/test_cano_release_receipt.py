import copy
import unittest
from scripts.cano_release_receipt import verify_release_receipt

R='aydinefe2025-svg/Benim-AI-asistan-m'
A='a'*40; B='b'*40; C='c'*40
J='12345678-1234-4234-8234-123456789abc'
BR='cano/owner-job-'+J

def fixture():
    return dict(job=dict(id=J,status='ci_verified',attempts=1,branch_name=BR,pr_url=f'https://github.com/{R}/pull/7',commit_sha=A,ci_run_url=f'https://github.com/{R}/actions/runs/10',deploy_id=None,finished_at=None),pr=dict(number=7,changed_files=2,merged=True,base='main',head=BR,head_repo_full_name=R,head_sha=A,merge_commit_sha=B),runs=[dict(id=i,name=n,head_sha=A,status='completed',conclusion='success') for i,n in [(10,'Core tests'),(11,'Public research checks'),(12,'CANO bounded self-release eligibility (read-only)')]],deploy=dict(id='dep-abc123',service_id='srv-dbiulm8473hc73amkjtg',status='live',commit_sha=C,finished_at='2026-11-29T20:20:10Z'),ancestry=dict(base_sha=B,head_sha=C,merge_base_sha=B,behind_by=0,status='ahead'),files=[dict(path='core/cano_development_status.py',status='modified',pr_blob='d'*40,live_blob='d'*40),dict(path='tests/test_cano_owner_code_progress.py',status='modified',pr_blob='e'*40,live_blob='e'*40)])

class ReleaseReceiptTests(unittest.TestCase):
    def test_exact_verified_release(self):
        v=verify_release_receipt(**fixture())
        self.assertIsNotNone(v)
        self.assertEqual(v['job_id'],J)
        self.assertEqual(v['deploy_id'],'dep-abc123')
        self.assertEqual(v['expected_status'],'ci_verified')
        self.assertEqual(v['finished_at'],'2026-11-29T20:20:10Z')
        self.assertEqual(v['live_sha'],C)
    def test_worker_branch_is_bound_to_the_same_job_and_still_needs_regression(self):
        f = fixture()
        branch = 'cano-autodev-' + J.replace('-', '')
        f['job']['branch_name'] = f['pr']['head'] = branch
        self.assertEqual(verify_release_receipt(**f)['expected_branch'], branch)
        f['pr']['head'] = f['job']['branch_name'] = 'cano-autodev-' + 'f' * 32
        self.assertIsNone(verify_release_receipt(**f))
        f['pr']['head'] = f['job']['branch_name'] = branch
        f['files'].pop()
        f['pr']['changed_files'] = 1
        self.assertIsNone(verify_release_receipt(**f))

    def test_mismatches_refused(self):
        for section,key,value in [('job','attempts',2),('job','status','running'),('job','deploy_id','dep-other'),('job','finished_at','2026-11-29T20:20:10Z'),('job','branch_name','wrong'),('job','pr_url','https://example.org/pull/7'),('job','ci_run_url',f'https://github.com/{R}/actions/runs/11'),('pr','number',8),('pr','merged',False),('pr','base','other'),('pr','head_repo_full_name','other/repo'),('pr','head_sha',C),('deploy','status','deactivated'),('deploy','service_id','srv-other'),('deploy','finished_at','bad'),('ancestry','base_sha',A),('ancestry','head_sha',A),('ancestry','merge_base_sha',A),('ancestry','behind_by',1),('ancestry','status','diverged')]:
            with self.subTest(section=section,key=key):
                f=fixture();f[section][key]=value
                self.assertIsNone(verify_release_receipt(**f))
    def test_missing_or_failed_evidence_refused(self):
        for change in ('missing_ci','failed_ci','wrong_head','duplicate_ci','missing_file','wrong_blob','duplicate_file','extra_file','deleted_file'):
            with self.subTest(change=change):
                f=fixture()
                if change=='missing_ci': f['runs'].pop()
                elif change=='failed_ci': f['runs'][0]['conclusion']='failure'
                elif change=='wrong_head': f['runs'][1]['head_sha']=B
                elif change=='duplicate_ci': f['runs'].append(copy.deepcopy(f['runs'][0]))
                elif change=='missing_file': f['files'].pop()
                elif change=='wrong_blob': f['files'][0]['live_blob']='f'*40
                elif change=='duplicate_file': f['files'].append(copy.deepcopy(f['files'][0]))
                elif change=='extra_file': f['files'].append(dict(path='app.py',status='modified',pr_blob='f'*40,live_blob='f'*40))
                elif change=='deleted_file': f['files'][0]['status']='removed'
                self.assertIsNone(verify_release_receipt(**f))
    def test_malformed_input_refused(self):
        for k in fixture():
            f=fixture();f[k]=None
            self.assertIsNone(verify_release_receipt(**f))

    def test_provider_file_count_must_match_complete_file_evidence(self):
        for count in (1, 3, True, None, '2'):
            with self.subTest(count=count):
                f = fixture()
                f['pr']['changed_files'] = count
                self.assertIsNone(verify_release_receipt(**f))
        f = fixture()
        del f['pr']['changed_files']
        self.assertIsNone(verify_release_receipt(**f))

    def test_complete_utc_provider_timestamp_required(self):
        for stamp in ('2026-11-29Z', '2026-11-29T20:20Z', '2026-11-29 20:20:10Z'):
            with self.subTest(stamp=stamp):
                f = fixture()
                f['deploy']['finished_at'] = stamp
                self.assertIsNone(verify_release_receipt(**f))
        for stamp in ('2026-11-29T20:20:10Z', '2026-11-29T20:20:10.004743Z'):
            with self.subTest(stamp=stamp):
                f = fixture()
                f['deploy']['finished_at'] = stamp
                self.assertEqual(verify_release_receipt(**f)['finished_at'], stamp)
