"""Owner-only, explicit dashboard entry to a provider-free local review audit."""
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid

from core.cano_offline_motor import OfflineMotor

def render_offline_review(st,colony,selected,*,owner_key=None):
    """Use only identity and agent selection established by the trusted parent panel."""
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    source=Path(colony.path).resolve()
    identity=hashlib.sha256(json.dumps([owner_key,str(source),selected]).encode()).hexdigest()
    key="cano_offline_review_v2_"+identity
    saved=st.session_state.get(key,{})
    if not isinstance(saved,dict):
        saved={}
    prior=saved.get("receipt")
    finished=isinstance(prior,dict) and prior.get("status")=="complete"
    label="Yeni modelsiz denetim" if finished else "Ders kuyruğunu modelsiz denetle"
    st.caption("Seçili uzmanın her kuyruğunda en fazla 51 kayıt okunur; 50 üzeri kayıt varsa 50+ gösterilir. "
               "Son denetimin iki ayrı okumasıdır; anlık toplam değildir. "
               "Model çağrılmaz ve dersler değiştirilmez.")
    if st.button(label,key=key+"_button"):
        job=uuid.uuid4().hex if finished or not isinstance(saved.get("job"),str) else saved["job"]
        st.session_state[key]={"job":job}
        try:
            motor=OfflineMotor(colony,source.with_name(source.name+".offline-review.sqlite3"),
                               scope=identity,approved_agents=[selected])
            prior=motor.run(job,[{"action":side,"agent_id":selected,"limit":51} for side in ("pending","accepted")])
        except (OSError,RuntimeError,ValueError,KeyError,sqlite3.Error):
            st.error("Denetim tamamlanmadı. Tamamlanan adımlar korundu; aynı düğmeyle devam edin.")
            return
        st.session_state[key]={"job":job,"receipt":prior}
    if isinstance(prior,dict) and prior.get("status")=="complete":
        n={row["action"]:("50+" if len(row["ids"])>50 else str(len(row["ids"])))
           for row in prior["results"]}
        st.success(f"Denetim tamamlandı: {n['pending']} bekleyen, {n['accepted']} kabul edilmiş. 0 model çağrısı.")
