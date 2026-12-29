"""Source intake only; no unseen schema assumptions or physical performance claims."""
import hashlib,json,pathlib,subprocess,urllib.request
URL="https://zenodo.org/records/18306410/files/TECNALIA.rar?download=1"
MD5="15daed06b32f5debc9f3d81f0afe31d4"
p=pathlib.Path("TECNALIA.rar")
with urllib.request.urlopen(URL,timeout=120) as r:
    data=r.read(20_000_001)
assert 0<len(data)<=20_000_000
assert hashlib.md5(data).hexdigest()==MD5
p.write_bytes(data)
listing=subprocess.run(["7z","l","-slt",str(p)],check=True,capture_output=True,text=True).stdout
receipt={"record":"18306410","publisher_md5":MD5,"sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data),"archive_listing":listing,"status":"SOURCE_VERIFIED_SCHEMA_REVIEW_REQUIRED","blind_performance_test_completed":False}
pathlib.Path("EPS_TECNALIA_INTAKE.json").write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
