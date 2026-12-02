from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parent
files=sorted([p for p in ROOT.rglob('*') if p.is_file() and p.name not in {'SHA256_MANIFEST.json'} and '__pycache__' not in p.parts])
data={'algorithm':'sha256','sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
(ROOT/'SHA256_MANIFEST.json').write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf8')
print('files',len(files))