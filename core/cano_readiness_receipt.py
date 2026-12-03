"""Private, owner-scoped aggregate of approved CANO learning evidence, without a model."""
import hashlib
from hmac import compare_digest
import json
from pathlib import Path
import sqlite3

SCHEMA="cano.readiness.v1"
MIN_EVIDENCE=2
NUMERIC=("accepted_lessons","inherited_lessons","distinct_evidence","minimum_distinct_evidence","provider_calls")
FIELDS=frozenset(NUMERIC)|{"schema","retrieval_ready","model_weights_updated"}

def _encode(data):
    return json.dumps(data,sort_keys=True,separators=(",",":")).encode("ascii")

def _unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:
            raise ValueError("duplicate receipt key")
        result[k]=v
    return result

def read_readiness_receipt(payload):
    """Validate the payload and checksum, not the identity of whoever produced it."""
    if type(payload) is not bytes or not 1<=len(payload)<=4096:
        raise ValueError("invalid receipt size")
    try:
        env=json.loads(payload,object_pairs_hook=_unique)
    except (ValueError,RecursionError) as e:
        raise ValueError("invalid receipt JSON") from e
    if type(env) is not dict or set(env)!={"receipt","sha256"}:
        raise ValueError("invalid envelope")
    body,h=env["receipt"],env["sha256"]
    if type(body) is not dict or set(body)!=FIELDS or type(h) is not str or not h.isascii():
        raise ValueError("invalid receipt")
    if body["schema"]!=SCHEMA or any(type(body[k]) is not int or body[k]<0 for k in NUMERIC):
        raise ValueError("invalid counts")
    total,minimum=body["accepted_lessons"],body["minimum_distinct_evidence"]
    if minimum!=MIN_EVIDENCE or max(body["inherited_lessons"],body["distinct_evidence"])>total or body["provider_calls"]!=0:
        raise ValueError("inconsistent receipt counters")
    if body["model_weights_updated"] is not False or body["retrieval_ready"] is not (body["distinct_evidence"]>=minimum):
        raise ValueError("inconsistent readiness")
    if not compare_digest(h,hashlib.sha256(_encode(body)).hexdigest()):
        raise ValueError("checksum mismatch")
    return body

def export_readiness_receipt(colony,selected):
    result=colony.evaluate_learning(selected,min_evidence=MIN_EVIDENCE)
    if result["agent_id"]!=selected:
        raise ValueError("unexpected agent")
    body={k:result[k] for k in ("accepted_lessons","inherited_lessons","distinct_evidence",
                             "retrieval_ready","model_weights_updated")}
    body.update(schema=SCHEMA,minimum_distinct_evidence=MIN_EVIDENCE,provider_calls=0)
    payload=_encode({"receipt":body,"sha256":hashlib.sha256(_encode(body)).hexdigest()})
    read_readiness_receipt(payload)
    return payload

def render_readiness_audit(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(_encode([owner_key,str(Path(colony.path).resolve()),selected])).hexdigest()
    key="cano_readiness_"+scope
    measured=st.button("Öğrenme hazırlığını modelsiz ölç",key=key+"_run")
    if measured:
        st.session_state.pop(key,None)
        try:
            st.session_state[key]=export_readiness_receipt(colony,selected)
        except (OSError,ValueError,KeyError,RuntimeError,sqlite3.Error):
            st.error("Öğrenme hazırlığı ölçülemedi. Eski sonuç gösterilmiyor.")
            return
    payload=st.session_state.get(key)
    if payload is None: return
    try:
        body=read_readiness_receipt(payload)
    except ValueError:
        st.session_state.pop(key,None)
        return
    if not measured:
        try:
            current=export_readiness_receipt(colony,selected)
        except (OSError,ValueError,KeyError,RuntimeError,sqlite3.Error):
            st.session_state.pop(key,None)
            st.error("Öğrenme hazırlığı yeniden doğrulanamadı. Eski sonuç gösterilmiyor.")
            return
        if not compare_digest(payload,current):
            st.session_state.pop(key,None)
            st.caption("Önceki ölçüm artık güncel değil. Yeniden ölç.")
            return
    verdict="Eşik karşılandı" if body["retrieval_ready"] else "Yeterli farklı kanıt yok"
    st.caption(f"{verdict}: {body['distinct_evidence']}/{MIN_EVIDENCE} farklı kabul edilmiş kanıt. "
               "Bu bir bellek hazırlığı ölçümüdür; görev başarısını veya model eğitimini göstermez.")
    st.download_button("Modelsiz öğrenme makbuzunu indir",data=payload,
                       file_name="cano_ogrenme_makbuzu.json",mime="application/json",key=key+"_download")

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description="Validate the checksum and invariants of a CANO readiness receipt.")
    p.add_argument("file",type=Path)
    a=p.parse_args()
    try:
        with a.file.open("rb") as f:
            body=read_readiness_receipt(f.read(4097))
    except (OSError,ValueError):
        p.exit(2,"Invalid readiness receipt.\n")
    print(json.dumps(body,sort_keys=True))
