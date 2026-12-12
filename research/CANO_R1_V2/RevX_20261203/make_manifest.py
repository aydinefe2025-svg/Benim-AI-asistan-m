import hashlib,json
from pathlib import Path
p=Path(__file__).resolve().parent
files={str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.rglob('*')) if f.is_file() and '__pycache__' not in f.parts and f.name not in ('SHA256_MANIFEST.json','TESTS.log','verify_package.py')}
(p/'SHA256_MANIFEST.json').write_text(json.dumps({'schema':'CANO_REV_X_SHA256_V1','files':files},sort_keys=True,indent=2)+'\n')
print('sealed',len(files))