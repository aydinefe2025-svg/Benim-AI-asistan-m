#!/usr/bin/env python3
"""Replays pinned Rev X/Rev Y and new Rev Z unit suites from clean extraction."""
import hashlib,io,json,re,subprocess,sys,tempfile,zipfile
from pathlib import Path
import revZ_keyed_hub as z
ROOT=Path(__file__).resolve().parent

def replay(out=None):
    z.source_gate()
    rec={'revision':'Rev Z','upstream_SHA256':z.SHA_Y,'suites':{},'real_robot_release':'NO_GO'}
    with tempfile.TemporaryDirectory(prefix='cano_revZ_replay_') as root:
        root=Path(root)
        with zipfile.ZipFile(z.SOURCE) as y:y.extractall(root/'revY')
        with zipfile.ZipFile(root/'revY/input/RevX_original_evidence.zip') as x:x.extractall(root/'revX')
        paths={'Rev X':root/'revX','Rev Y':root/'revY','Rev Z':ROOT}
        modules={'Rev X':'test_revX','Rev Y':'test_revY','Rev Z':'test_revZ'}
        for k,mod in modules.items():
            p=subprocess.run([sys.executable,'-m','unittest','-q',mod],cwd=paths[k],capture_output=True,text=True,timeout=80)
            log=(p.stdout or '')+'\n'+(p.stderr or '')
            found=re.search(r'Ran (\d+) tests?',log)
            if p.returncode!=0 or not found or re.search(r'FAILED|ERROR',log) or not re.search(r'\bOK\b',log):
                raise z.GateError(f'Incomplete/failed {k}: rc={p.returncode}; {log[-1200:]}')
            rec['suites'][k]={'tests_passed':int(found.group(1)),'failed':0,'exit_code':p.returncode}
    rec['total_distinct_passed']=sum(x['tests_passed'] for x in rec['suites'].values())
    if rec['total_distinct_passed']!=118:raise z.GateError('Unexpected total test count')
    p=Path(out or ROOT/'output/REV_Z_REPLAY_RECEIPT.json')
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(rec,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
    return rec
if __name__=='__main__':print(json.dumps(replay(),indent=2))