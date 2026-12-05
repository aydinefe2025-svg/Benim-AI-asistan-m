"""One explicitly selected provider-free tool at a time in the verified owner panel."""
import hashlib
import json
from pathlib import Path

from core.cano_offline_lesson import render_offline_lesson
from core.cano_offline_review_panel import render_offline_review
from core.cano_readiness_receipt import render_readiness_audit
from core.cano_measurement_csv import render_measurement_audit
from core.cano_measurement_compare import render_measurement_compare

def render_offline_workspace(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    tools={
        "Ders kuyruğu":(render_offline_review,True),
        "Öğrenme makbuzu":(render_readiness_audit,True),
        "Onaylı ders bul":(render_offline_lesson,True),
        "Ölçüm hesabı":(render_measurement_audit,False),
        "İki CSV'yi karşılaştır":(render_measurement_compare,False),
    }
    st.caption("Bu çalışma alanı, seçtiğin işlemi model bağlantısı olmadan yürütür.")
    label=st.selectbox("Modelsiz çalışma alanı",list(tools),key="cano_offline_tool_"+scope)
    if label not in tools:
        return
    render,agent_specific=tools[label]
    if agent_specific:
        render(st,colony,selected,owner_key=owner_key)
    else:
        render(st,owner_key=owner_key)
