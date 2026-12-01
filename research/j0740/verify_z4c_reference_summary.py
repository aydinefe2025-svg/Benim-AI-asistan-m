import hashlib,json,re,zipfile,sys
from pathlib import Path
TARGETS=('magTOV_Z4c_AMR','magTOV_Z4c_AMR_SC','magTOV_Z4c_AMR_SC_gauge_register','magTOV_Z4c_AMR_SC_reflux','magTOV_Z4c_AMR_order4')
def parse(s,rank):
    def num(k,v):
        matches=re.findall(r'^\s*'+re.escape(k)+r'\s*->\s*(\d+)\s*$',s,re.M)
        assert matches==[str(v)],(k,matches)
    for k,v in [('Processes',rank),('Total available tests',24),('Unrunnable tests',0),('Runnable tests',24),('Number of tests passed',24),('Number failed',0)]:num(k,v)
    passed=s.split('  Tests passed:\n');assert len(passed)==2
    names=re.findall(r'^    (\S+) \(from AsterX\)\s*$',passed[1],re.M)
    assert len(names)==len(set(names))==24
    counts={}
    for target in TARGETS:
        assert target in names
        m=re.findall(r'^\s*AsterX: '+re.escape(target)+r'\s*\n\s*Success: (\d+) files compared,',s,re.M)
        assert len(m)==1 and int(m[0])>0,(target,m)
        counts[target]=int(m[0])
    return {'rank':rank,'passed':24,'failed':0,'z4c_file_comparisons':counts,'upstream_tolerance_only':True}
def audit(path):
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest()=='962756dfb5dae2300ad2bbf09b6d8f0bf13d0ebfd3d54b6a6951a7a6f13bcf42'
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        reports=[]
        for rank in (1,2):
            base=f'workspace/simulations/TestJob01_temp_{rank}/output-0000'
            b=z.read(base+'/TEST/sim/summary.log');assert b==z.read(base+'-active/TEST/sim/summary.log')
            s=b.decode(); reports.append(parse(s,rank))
            for bad in (s.replace('Number failed            -> 0','Number failed            -> 1'),s.replace('Number of tests passed   -> 24','Number of tests passed   -> 23'),s.replace('    magTOV_Z4c_AMR (from AsterX)','    missing (from AsterX)')):
                try:parse(bad,rank)
                except AssertionError:pass
                else:raise AssertionError('negative accepted')
        assert z.read('evidence/asterx-commit.txt').decode().strip()=='798923260dbaecbfc1b3f68f2ed76295f0e9b11b'
        assert 'sha256:8ad8994a62e619ed7f7805958c59da1b3ae7c9cf331bbd9021295c0489e67028' in z.read('evidence/image.txt').decode()
        return {'reference_tests_passed':48,'z4c_cases_passed':10,'ranks':reports,'physical_stability_certified':False,'raw_output_recomputed':False,'native_executable_sha256':z.read('evidence/native-executable.sha256').decode().split()[0]}
if __name__=='__main__':print(json.dumps(audit(sys.argv[1]),indent=2))
