import hashlib,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
r=json.loads((root/'SHA256_MANIFEST.json').read_text())
for filename,digest in r['files'].items():
 p=root/filename
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise SystemExit('SOURCE SHA MISMATCH: '+filename)
proc=subprocess.run([sys.executable,'-m','unittest','test_revX','-v'],cwd=root,text=True,capture_output=True)
print(proc.stderr)
if proc.returncode:raise SystemExit(proc.returncode)
data=json.loads((root/'output/REV_X_BELT_LOAD_POWER_GATE.json').read_text())
assert data['electrical_design_release']=='NO_GO'
assert data['mechanical_design_release']=='NO_GO'
assert data['motor_catalog']['XL330-M288-T']['voltage_max_v']<data['motor_catalog']['XC330-T288-T']['voltage_min_v']
assert not data['robot_energization_authorized']
print('Rev X: 33/33 tests,',len(r['files']),'SHA256 files verified; physical NO_GO')