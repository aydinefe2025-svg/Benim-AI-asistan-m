import unittest
from scripts.cano_cycle6_github_witness import verify, REPO, HEAD, MERGE, LIVE, JOB, APPROVAL

class Witness(unittest.TestCase):
    def fixture(self):
        base=f'/repos/{REPO}'
        routes={
            base+'/pulls/1129': {'merged':True,'base':{'ref':'main'},'head':{'sha':HEAD,'ref':'cano/owner-job-'+JOB,'repo':{'full_name':REPO}},'merge_commit_sha':MERGE,'changed_files':2},
            base+'/issues/comments/7289718655': {'body':APPROVAL,'user':{'login':'aydinefe2025-svg','id':329186393},'issue_url':f'https://api.github.com/repos/{REPO}/issues/95','id':7289718655},
            base+f'/compare/{MERGE}...{LIVE}': {'status':'ahead','behind_by':0,'merge_base_commit':{'sha':MERGE}},
        }
        for i,name in [(46302035893,'Core tests'),(46302035903,'Public research checks'),(46302035901,'CANO bounded self-release eligibility (read-only)')]:
            routes[base+f'/actions/runs/{i}']={'id':i,'name':name,'head_sha':HEAD,'status':'completed','conclusion':'success'}
        paths=['core/cano_development_status.py','tests/test_cano_owner_code_progress.py']
        routes[base+'/pulls/1129/files?per_page=100']=[{'filename':p,'status':'modified','sha':'a'*40} for p in paths]
        for p in paths:
            for sha in [HEAD,LIVE]:
                routes[base+f'/contents/{p}?ref={sha}']={'sha':'a'*40,'type':'file'}
        return routes
    def test_valid(self):
        self.assertTrue(verify(self.fixture().__getitem__))
    def test_failed_ci(self):
        x=self.fixture(); x[f'/repos/{REPO}/actions/runs/46302035893']['conclusion']='failure'; self.assertFalse(verify(x.__getitem__))
    def test_wrong_author(self):
        x=self.fixture(); x[f'/repos/{REPO}/issues/comments/7289718655']['user']['id']=0; self.assertFalse(verify(x.__getitem__))
    def test_wrong_blob(self):
        x=self.fixture(); x[f'/repos/{REPO}/contents/core/cano_development_status.py?ref={LIVE}']['sha']='b'*40; self.assertFalse(verify(x.__getitem__))
    def test_missing_input(self):
        self.assertFalse(verify({}.__getitem__))
