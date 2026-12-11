"""Read-only GitHub witness for Cycle6. Not a release approval or finalizer."""
import json
import os
import re
from urllib.request import Request, HTTPRedirectHandler, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

REPO='aydinefe2025-svg/Benim-AI-asistan-m'
HEAD='4f431b10b8c04ee63242642f934da0c284a54cb7'
MERGE='e09373da336eb0def683ba3174d31b03802ea7c6'
LIVE='715f426c2ff11e307f6a12796f6c1c1f7dc5ec64'
JOB='5b774f2b-fc69-4a1b-aad2-6640df578360'
APPROVAL='Cycle6 doğrulama kanıtlarını onaylıyorum. Güvenli kapanış işleminin gerçekleştirilmesine izin veriyorum.'
RUNS={46302035893:'Core tests',46302035903:'Public research checks',46302035901:'CANO bounded self-release eligibility (read-only)'}
PATHS={'core/cano_development_status.py','tests/test_cano_owner_code_progress.py'}


def verify(get):
    b=f'/repos/{REPO}'
    try:
        p=get(b+'/pulls/1129')
        if not (p['merged'] is True and p['base']['ref']=='main' and p['head']['sha']==HEAD and p['head']['ref']=='cano/owner-job-'+JOB and p['head']['repo']['full_name']==REPO and p['merge_commit_sha']==MERGE and p['changed_files']==2):
            return False
        a=get(b+'/issues/comments/7289718655')
        if not (a['id']==7289718655 and a['user']['id']==329186393 and a['user']['login']=='aydinefe2025-svg' and a['body'].strip()==APPROVAL and a['issue_url']==f'https://api.github.com{b}/issues/95'):
            return False
        for i,name in RUNS.items():
            r=get(b+f'/actions/runs/{i}')
            if not (r['id']==i and r['name']==name and r['head_sha']==HEAD and r['status']=='completed' and r['conclusion']=='success'):
                return False
        c=get(b+f'/compare/{MERGE}...{LIVE}')
        if not (c['status']=='ahead' and c['behind_by']==0 and c['merge_base_commit']['sha']==MERGE):
            return False
        files=get(b+'/pulls/1129/files?per_page=100')
        if len(files)!=2 or {f['filename'] for f in files}!=PATHS:
            return False
        for f in files:
            if f['status']!='modified' or not re.fullmatch('[0-9a-f]{40}',f['sha']):
                return False
            for sha in (HEAD,LIVE):
                x=get(b+f'/contents/{f["filename"]}?ref={sha}')
                if x['type']!='file' or x['sha']!=f['sha']:
                    return False
        return True
    except (KeyError,TypeError,ValueError,AttributeError,OSError):
        return False


def main():
    token=os.environ.get('GH_TOKEN')
    if not token:
        print('GitHub witness unavailable: missing token')
        return 1
    def get(path):
        req=Request('https://api.github.com'+path,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},method='GET')
        with urlopen(req,timeout=15) as response:
            return json.load(response)
    ok=verify(get)
    print('GitHub evidence: '+('PASS' if ok else 'FAIL'))
    print('Historical live SHA only. Fresh Render/DB evidence and independent approval/execution are NOT established by this check. No write authority.')
    return 0 if ok else 1


if __name__=='__main__':
    raise SystemExit(main())
