from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent
ignore={'SHA256_MANIFEST.json'}
files={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*')) if p.is_file() and str(p.relative_to(root)) not in ignore and '__pycache__' not in p.parts}
(root/'SHA256_MANIFEST.json').write_text(json.dumps({'algorithm':'SHA-256','files':files},indent=2,sort_keys=True)+'\n')
print('manifest',len(files),'files')