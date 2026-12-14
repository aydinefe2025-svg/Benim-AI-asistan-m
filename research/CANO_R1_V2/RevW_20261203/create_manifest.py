import hashlib,json
from pathlib import Path
p=Path(__file__).resolve().parent
files={}
for f in sorted(p.rglob('*')):
    if f.is_file() and f.name!='SHA256_MANIFEST.json' and '__pycache__' not in f.parts:
        files[f.relative_to(p).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
(p/'SHA256_MANIFEST.json').write_text(json.dumps({'schema':'CANO_REV_W_SHA256_MANIFEST_V1','files':files},indent=2,sort_keys=True)+'\n')