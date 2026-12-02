"""Analyze immutable, completed native evolution without rerunning it."""
import hashlib, pathlib, shutil, sys, zipfile
from native_coupled_candidate import analyze

FILES=('z4c-hc','z4c-mtc','hydrobasex-rho','asterx-con2prim_flag','z4c-theta')
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def copy(z,suffix,dst):
    names=[n for n in z.namelist() if n==suffix or n.endswith('/'+suffix)]
    assert len(names)==1,(suffix,names)
    dst.parent.mkdir(parents=True,exist_ok=True)
    with z.open(names[0]) as i,dst.open('wb') as o:shutil.copyfileobj(i,o)
def main(native,candidate,baseline,root):
    assert sha(native)=='53d34bb5b6f891bee878f53fba264b95f3e678e712f8d695599da60fa7d95a53'
    assert sha(candidate)=='e354b1cdb123e91d4a844b4b44daae6fe9f8841e29ca97709542cfe0d6caccf9'
    assert sha(baseline)=='eafdb8a21d8f6701373aa95ce664cdea8631e74d6a9a4a6a64986a892a6f7b45'
    root.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(candidate) as z:
        copy(z,'candidate.bin',root/'initial/direct.bin')
    expected='ffe8829b93a5a716e881d76f22aed89526536819a989ac212535b6649e645f7e'
    assert sha(root/'initial/direct.bin')==expected
    with zipfile.ZipFile(native) as z:
        copy(z,'conformal.log',root/'conformal.log')
        copy(z,'candidate.sha256',root/'archived-candidate.sha256')
        assert (root/'archived-candidate.sha256').read_text().split()[0]==expected
        for f in FILES:copy(z,'conformal/norms/'+f+'.tsv',root/'conformal/norms'/ (f+'.tsv'))
        raw=[n for n in z.namelist() if 'conformal/' in n and n.endswith('.tsv') and '/norms/' not in n and ('z4c' in n.lower() or 'hydrobasex' in n.lower())]
    with zipfile.ZipFile(baseline) as z:
        for f in FILES:copy(z,'legacy/norms/'+f+'.tsv',root/'reference/norms'/ (f+'.tsv'))
    # Read the exact prior native output. The analyzer intentionally checks
    # candidate initial density, not the original density; all other gates unchanged.
    analyze('conformal',root)
    import json
    p=root/'conformal-result.json'; result=json.loads(p.read_text())
    result['raw_spatial_files']=len(raw)
    result['archived_evolution_run']=46885938413
    result['archived_native_artifact']=15607687374
    result['verified_candidate_sha256']=expected
    result['native_evolution_repeated']=False
    p.write_text(json.dumps(result,indent=2,allow_nan=False))
    print('ARCHIVED_NATIVE_RESULT',json.dumps(result,allow_nan=False),flush=True)
if __name__=='__main__':main(*sys.argv[1:4],pathlib.Path(sys.argv[4]))
