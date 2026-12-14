from pathlib import Path
import hashlib,json,subprocess,sys,zipfile
root=Path(__file__).resolve().parent
j=json.loads((root/'SHA256_MANIFEST.json').read_text())
for name,expected in j['files'].items():
    f=root/name
    if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=expected:
        raise SystemExit('HASH FAILURE: '+name)
from revW_vendor_interface import REV_V_ARCHIVE_SHA,bench_guard
assert hashlib.sha256((root/'input/RevV_original_provenance.zip').read_bytes()).hexdigest()==REV_V_ARCHIVE_SHA
with zipfile.ZipFile(root/'input/RevV_original_provenance.zip') as z:
    assert z.testzip() is None
state=json.loads((root/'output/BENCH_AND_SOURCE_GATE.json').read_text())
assert state['physical_robot_release']=='NO_GO' and state['digest_conflict'] is True
assert len(state['models'])==3 and state['robot_energization_authorized'] is False
p=subprocess.run([sys.executable,'-m','unittest','test_revW','-q'],cwd=root,check=True)
print('PASS: '+str(len(j['files']))+' files SHA verified, old Rev V archive pinned, 19 Rev W tests PASS, physical NO_GO')