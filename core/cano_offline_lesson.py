"""Re-display the selected agent's approved lesson for an exactly repeated task."""
import hashlib
import json
import sqlite3
from pathlib import Path

MAX_QUERY=600
MAX_SHOWN=1800

def find_offline_lesson(colony,selected,query):
    """Return stored text as data. Never executes lessons, invokes providers or guesses."""
    if type(query) is not str or not 1 <= len(query.strip()) <= MAX_QUERY:
        raise ValueError("A bounded task is required")
    outcome={"status":"no_match","provider_calls":0}
    with colony._db() as db:
        if db.execute("SELECT 1 FROM colony_agents WHERE id=? AND state='active'",(selected,)).fetchone() is None:
            return outcome
        # Two different approved lesson texts for the *same* task are not resolved
        # based on recency; explicitly abstain. Agreement keeps a stable record ID.
        rows=db.execute(
            "SELECT f.id,f.lesson,f.evidence FROM colony_feedback AS f JOIN ("
            "SELECT MIN(id) AS id FROM colony_feedback "
            "WHERE agent_id=? AND accepted=1 AND task COLLATE BINARY=? "
            "AND TRIM(evidence)<>'' GROUP BY lesson COLLATE BINARY ORDER BY id LIMIT 2"
            ") AS matches ON f.id=matches.id ORDER BY f.id",
            (selected,query.strip())).fetchall()
    if len(rows)>1:
        outcome["status"]="ambiguous"
    elif rows:
        lesson=rows[0]["lesson"]
        outcome.update(status="found",feedback_id=rows[0]["id"],lesson=lesson[:MAX_SHOWN],
                       excerpt=len(lesson)>MAX_SHOWN, evidence=rows[0]["evidence"][:MAX_SHOWN],
                       evidence_excerpt=len(rows[0]["evidence"])>MAX_SHOWN)
    return outcome

def render_offline_lesson(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_reuse_lesson_"+scope
    with st.form(key,clear_on_submit=False):
        query=st.text_input("Daha önceki görev metni",max_chars=MAX_QUERY)
        submit=st.form_submit_button("Onaylı dersi modelsiz bul")
    if not submit:
        return
    try:
        result=find_offline_lesson(colony,selected,query)
    except (OSError,ValueError,KeyError,sqlite3.Error):
        st.warning("Arama tamamlanmadı. Görev metnini kontrol et.")
        return
    if result["status"]=="ambiguous":
        st.warning("Aynı görev için çelişen onaylı dersler var. Hiçbiri seçilmedi.")
    elif result["status"]=="found":
        suffix=" · metin kısaltıldı" if result["excerpt"] else ""
        st.caption(f"Onaylı ders #{result['feedback_id']} · 0 model çağrısı{suffix}")
        st.text(result["lesson"])
        st.caption("Özgün kayıttaki kanıt referansı (bağımsız doğrulama değildir)"
                   + (" · kısaltıldı" if result["evidence_excerpt"] else ""))
        st.text(result["evidence"])
    else:
        st.caption("Bu görev için seçili uzmanda tam eşleşen onaylı ders yok. Model çağrılmadı.")
