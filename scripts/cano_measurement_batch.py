"""Continue a fixed, model-free CSV job list in an explicit local work directory."""
import argparse
from contextlib import closing
import hashlib
import decimal
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import sys

from core import cano_measurement_compare as _compare_engine
from core import cano_measurement_csv as _summary_engine

from core.cano_measurement_compare import compare_measurements, verify_measurement_comparison
from core.cano_measurement_csv import summarize_measurements

SCHEMA="cano.measurement_batch.v1"
APP_ID=0x43414E4F
STATE=".cano-measurement-batch.sqlite3"
MAX_JOBS=32
MAX_CSV=512_000

class VerificationError(RuntimeError):
    pass

NAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")
PART=re.compile(r"[\w.-][\w .-]{0,99}",re.UNICODE)

def _json(x): return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False)
def _sha(b): return hashlib.sha256(b).hexdigest()

def _engine_fingerprints():
    def source(path):
        content=Path(path).read_bytes().replace(b"\r\n",b"\n")
        return _sha(content)
    runner=source(__file__)
    runtime=[sys.implementation.name, list(sys.version_info[:3]),
             getattr(decimal,"__libmpdec_version__",None)]
    return {"summary":_sha(_json([SCHEMA,runner,runtime,source(_summary_engine.__file__),source(_compare_engine.__file__)]).encode()),
            "compare":_sha(_json([SCHEMA,runner,runtime,source(_compare_engine.__file__)]).encode())}
def _unique(rows):
    out={}
    for k,v in rows:
        if k in out: raise ValueError("Duplicate manifest key.")
        out[k]=v
    return out

def _relative(s,suffix):
    if type(s) is not str or not s or len(s)>240 or "\\" in s or ":" in s:
        raise ValueError("Use a relative file name inside the work directory.")
    parts=s.split("/")
    if any(part in (".","..") or not PART.fullmatch(part) for part in parts):
        raise ValueError("Invalid relative file path.")
    if PurePosixPath(s).suffix.lower()!=suffix:
        raise ValueError("Unexpected file type.")
    return s

def _read(root,s,limit):
    p=(root/s).resolve(strict=True)
    if not p.is_relative_to(root) or not stat.S_ISREG(p.stat().st_mode):
        raise ValueError("Input must be an ordinary file inside the work directory.")
    with p.open("rb") as f:
        data=f.read(limit+1)
    if len(data)>limit: raise ValueError("Input exceeds size limit.")
    return data

def _plan(raw):
    try: data=json.loads(raw,object_pairs_hook=_unique)
    except (ValueError,RecursionError) as e: raise ValueError("Invalid JSON job list.") from e
    if type(data) is not dict or set(data)!={"schema","jobs"} or data["schema"]!=SCHEMA or (
        type(data["jobs"]) is not list or not 1<=len(data["jobs"])<=MAX_JOBS):
        raise ValueError("Invalid job list format.")
    seen=set()
    for j in data["jobs"]:
        if type(j) is not dict:
            raise ValueError("Invalid job.")
        op=j.get("op")
        if op=="summary": required={"id","op","input"}; sources=("input",)
        elif op=="compare": required={"id","op","left","right","tolerance"}; sources=("left","right")
        else: raise ValueError("Unknown job operation.")
        if not required<=j.keys() or j.keys()-required-{"after"}:
            raise ValueError("Invalid job fields.")
        key=j["id"]; deps=j.get("after",[])
        if type(key) is not str or not NAME.fullmatch(key) or key in seen:
            raise ValueError("Invalid or duplicate job ID.")
        if type(deps) is not list or any(type(d) is not str or d not in seen for d in deps) or len(deps)!=len(set(deps)):
            raise ValueError("Dependencies must refer to distinct earlier jobs.")
        for source in sources: _relative(j[source],".csv")
        if op=="compare" and (type(j["tolerance"]) is not str or not 1<=len(j["tolerance"])<=32):
            raise ValueError("Tolerance must be a decimal string.")
        seen.add(key)
    return data["jobs"]

def _verified_cache(raw,checksum,job,sources):
    """Recheck saved results against source bytes, not just an unkeyed checksum."""
    if type(raw) is not str or type(checksum) is not str:
        return None
    if _sha(raw.encode())!=checksum:
        return None
    try:
        saved=json.loads(raw,object_pairs_hook=_unique)
        if type(saved) is not dict or type(saved.get("report")) is not dict:
            return None
        report=saved["report"]
        if job["op"]=="summary":
            expected={"status":"ok","report":_summary_engine._reference_summary(sources[0])}
        else:
            verification=verify_measurement_comparison(*sources,_json(report).encode(),job["tolerance"])
            expected={"status":"different" if verification["comparison_status"]=="different" else "ok",
                      "report":report,"verification":verification}
        if _json(saved)==_json(expected):
            return saved
    except (ValueError,TypeError,KeyError,RecursionError):
        pass
    return None

def run_batch(workspace,manifest,max_jobs=MAX_JOBS):
    if type(max_jobs) is not int or not 1<=max_jobs<=MAX_JOBS: raise ValueError("Invalid job limit.")
    root=Path(workspace).resolve(strict=True)
    jobs=_plan(_read(root,_relative(manifest,".json"),64_000))
    engines=_engine_fingerprints()
    state=root/STATE
    for p in (state,root/(STATE+"-journal"),root/(STATE+"-wal"),root/(STATE+"-shm")):
        if p.is_symlink() or p.exists() and (not p.is_file() or p.stat().st_nlink!=1):
            raise ValueError("Unsafe local journal.")
    statuses={}; fingerprints={}; results=[]; executed=reused=0
    with closing(sqlite3.connect(state,timeout=8)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        with db:
            db.execute("BEGIN IMMEDIATE")
            app_id=db.execute("PRAGMA application_id").fetchone()[0]
            if app_id==0 and db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None:
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("CREATE TABLE cached_jobs (fingerprint TEXT PRIMARY KEY, result TEXT NOT NULL, sha TEXT NOT NULL)")
            elif app_id!=APP_ID:
                raise ValueError("The journal belongs to another application.")
        for j in jobs:
            ident=j["id"]; op=j["op"]; deps=j.get("after",[])
            if any(statuses[d] not in ("ok","pending") for d in deps):
                item={"status":"blocked","dependencies":deps}
            elif any(statuses[d]=="pending" for d in deps):
                item={"status":"pending"}
            else:
                try:
                    paths=("input",) if op=="summary" else ("left","right")
                    sources=[_read(root,j[p],MAX_CSV) for p in paths]
                    fingerprint=_sha(_json([SCHEMA,engines[op],j,[_sha(b) for b in sources],[fingerprints[d] for d in deps]]).encode())
                    fingerprints[ident]=fingerprint
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        row=db.execute("SELECT result,sha FROM cached_jobs WHERE fingerprint=?",(fingerprint,)).fetchone()
                        memo=_verified_cache(row[0],row[1],j,sources) if row else None
                        if memo is not None:
                            item=memo; reused+=1
                        elif executed>=max_jobs:
                            item={"status":"pending"}
                        else:
                            executed+=1
                            report=summarize_measurements(sources[0]) if op=="summary" else compare_measurements(*sources,j["tolerance"])
                            item={"status":"different" if report.get("status")=="different" else "ok","report":report}
                            if op=="compare":
                                try:
                                    item["verification"]=verify_measurement_comparison(
                                        *sources,_json(report).encode(),j["tolerance"])
                                except ValueError as e:
                                    raise VerificationError("Independent comparison verification failed.") from e
                            payload=_json(item)
                            db.execute("INSERT OR REPLACE INTO cached_jobs VALUES(?,?,?)",
                                       (fingerprint,payload,_sha(payload.encode())))
                except VerificationError:
                    item={"status":"verification_failed"}
                except (OSError,ValueError):
                    item={"status":"invalid","reason":"Input missing, invalid, or outside the work directory."}
            statuses[ident]=item["status"]
            results.append({"id":ident,**item})
    status="paused" if "pending" in statuses.values() else "complete" if all(s=="ok" for s in statuses.values()) else "attention"
    return {"schema":SCHEMA,"status":status,"jobs":results,"executed":executed,"reused":reused,
            "provider_calls":0,"engine_fingerprints":engines}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workspace")
    p.add_argument("manifest")
    p.add_argument("--max-jobs",type=int,default=MAX_JOBS)
    a=p.parse_args()
    try: r=run_batch(a.workspace,a.manifest,a.max_jobs)
    except (OSError,ValueError,sqlite3.Error):
        p.exit(2,"Invalid job list, work directory, or journal.\n")
    print(_json(r))
    return {"complete":0,"attention":3,"paused":4}[r["status"]]

if __name__=="__main__": raise SystemExit(main())
