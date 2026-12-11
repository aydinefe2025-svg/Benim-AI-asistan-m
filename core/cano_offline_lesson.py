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
    with colony._db() as db:
        return _find_in_db(db,selected,query.strip())


def _find_in_db(db,selected,query):
    outcome={"status":"no_match","provider_calls":0}
    if db.execute("SELECT 1 FROM colony_agents WHERE id=? AND state='active'",(selected,)).fetchone() is None:
        return outcome
    rows=db.execute(
        "SELECT f.id,f.lesson,f.evidence FROM colony_feedback AS f JOIN ("
        "SELECT MIN(id) AS id FROM colony_feedback "
        "WHERE agent_id=? AND accepted=1 AND task COLLATE BINARY=? "
        "AND TRIM(evidence)<>'' GROUP BY lesson COLLATE BINARY ORDER BY id LIMIT 2"
        ") AS matches ON f.id=matches.id ORDER BY f.id",
        (selected,query)).fetchall()
    if len(rows)>1:
        outcome["status"]="ambiguous"
    elif rows:
        lesson=rows[0]["lesson"]
        outcome.update(status="found",feedback_id=rows[0]["id"],lesson=lesson[:MAX_SHOWN],
                       excerpt=len(lesson)>MAX_SHOWN,evidence=rows[0]["evidence"][:MAX_SHOWN],
                       evidence_excerpt=len(rows[0]["evidence"])>MAX_SHOWN)
    return outcome


def benchmark_offline_retrieval(colony,selected,cases):
    """Measure exact retrieval versus an always-abstain baseline on supplied labels.
    All cases share one SQLite read snapshot; only aggregate counts are returned.
    """
    if type(cases) is not list or not 1<=len(cases)<=100:
        raise ValueError("Expected 1 to 100 labeled cases")
    labels=[]
    seen=set()
    for case in cases:
        if type(case) is not dict or type(case.get("task")) is not str:
            raise ValueError("Invalid benchmark case")
        task=case["task"].strip()
        status=case.get("expected_status")
        if not 1<=len(task)<=MAX_QUERY or task in seen or status not in ("found","no_match","ambiguous"):
            raise ValueError("Invalid or duplicate benchmark task")
        keys={"task","expected_status"}|({"expected_lesson"} if status=="found" else set())
        lesson=case.get("expected_lesson")
        if set(case)!=keys or (status=="found" and (type(lesson) is not str or not 1<=len(lesson)<=MAX_SHOWN)):
            raise ValueError("Invalid expected lesson")
        labels.append((task,status,lesson))
        seen.add(task)
    result={"total":len(labels),"passed":0,"baseline_passed":sum(s=="no_match" for _,s,_ in labels),
            "correct_hits":0,"correct_abstentions":0,"missed_hits":0,"wrong_hits":0,
            "unexpected_hits":0,"wrong_abstentions":0,"provider_calls":0,
            "model_weights_updated":False}
    with colony._db() as db:
        db.execute("BEGIN")
        if db.execute("SELECT 1 FROM colony_agents WHERE id=? AND state='active'",(selected,)).fetchone() is None:
            raise ValueError("Active selected agent required")
        for task,status,lesson in labels:
            got=_find_in_db(db,selected,task)
            actual=got["status"]
            if status=="found":
                if actual!="found":
                    result["missed_hits"]+=1
                elif got.get("excerpt") or got["lesson"]!=lesson:
                    result["wrong_hits"]+=1
                else:
                    result["correct_hits"]+=1
            elif actual==status:
                result["correct_abstentions"]+=1
            elif actual=="found":
                result["unexpected_hits"]+=1
            else:
                result["wrong_abstentions"]+=1
    result["passed"]=result["correct_hits"]+result["correct_abstentions"]
    return result


def audit_approved_lesson_coverage(colony, selected, *, limit=100):
    """Read exact-task coverage, not measured task success or model learning."""
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Invalid coverage task limit")
    with colony._db() as db:
        rows = db.execute(
            "SELECT COUNT(DISTINCT f.lesson COLLATE BINARY) "
            "FROM colony_feedback f JOIN colony_agents a ON a.id=f.agent_id "
            "WHERE f.agent_id=? AND a.state='active' AND f.accepted=1 "
            "AND TRIM(f.evidence)<>'' "
            "GROUP BY f.task COLLATE BINARY ORDER BY f.task COLLATE BINARY LIMIT ?",
            (selected, limit + 1)).fetchall()
    checked = rows[:limit]
    conflicting = sum(row[0] > 1 for row in checked)
    return {"tasks_checked": len(checked),
            "unambiguous_tasks": len(checked) - conflicting,
            "conflicting_tasks": conflicting,
            "truncated": len(rows) > limit,
            "provider_calls": 0}


def read_approved_knowledge_graph(colony, selected, *, limit=50):
    """Read provenance graph of selected active agent's persisted approved lessons.

    The trusted owner-bound colony is supplied by the caller. This projection
    never writes, traverses other agents, or treats approval as verified truth.
    """
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid graph row limit")
    with colony._db() as db:
        rows=db.execute(
            "SELECT f.id,substr(f.task,1,?),substr(f.lesson,1,?),substr(f.evidence,1,?) "
            "FROM colony_feedback f JOIN colony_agents a ON a.id=f.agent_id "
            "WHERE f.agent_id=? AND a.state='active' AND f.accepted=1 "
            "AND TRIM(f.evidence)<>'' ORDER BY f.id DESC LIMIT ?",
            (MAX_SHOWN+1,MAX_SHOWN+1,MAX_SHOWN+1,selected,limit+1)).fetchall()
    truncated=len(rows)>limit
    nodes,edges={},[]
    def node(kind,text):
        if len(text)>MAX_SHOWN:
            raise ValueError("Graph record exceeds text limit")
        key=hashlib.sha256(json.dumps([kind,text],ensure_ascii=False).encode("utf-8")).hexdigest()
        nodes[key]={"id":key,"kind":kind,"label":text}
        return key
    for fid,task,lesson,evidence in reversed(rows[:limit]):
        task_id=node("task",task)
        lesson_id=node("lesson",lesson)
        evidence_id=node("evidence",evidence)
        edges.extend([
            {"from":task_id,"to":lesson_id,"relation":"approved_lesson","feedback_id":fid},
            {"from":lesson_id,"to":evidence_id,"relation":"stored_evidence","feedback_id":fid},
        ])
    graph={"nodes":[nodes[key] for key in sorted(nodes)],"edges":edges,"truncated":truncated}
    digest=hashlib.sha256(json.dumps(graph,sort_keys=True,ensure_ascii=False,
                                     separators=(",",":")).encode("utf-8")).hexdigest()
    return {**graph,"sha256":digest,"independently_verified":False,"provider_calls":0}


def render_approved_knowledge_graph(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    st.caption("Seçili uzmanın kalıcı onaylı derslerinden görev, ders ve kanıt bağlantıları. Bağımsız doğrulama değildir.")
    if not st.button("Onaylı bilgi grafiğini oku",key="cano_knowledge_graph_"+scope):
        return
    try:
        graph=read_approved_knowledge_graph(colony,selected)
        coverage=audit_approved_lesson_coverage(colony,selected)
    except (OSError,ValueError,KeyError,sqlite3.Error):
        st.warning("Bilgi grafiği okunamadı veya kayıt boyutu sınırı aşıldı.")
        return
    if graph["truncated"]:
        st.caption("En yeni 50 kayıt gösteriliyor; grafik tüm geçmişi kapsamıyor.")
    st.caption(f"Modelsiz kapsam denetimi: {coverage['tasks_checked']} görev, "
               f"{coverage['unambiguous_tasks']} tek anlamlı, "
               f"{coverage['conflicting_tasks']} çelişkili. "
               "Görev başarısı veya model eğitimi ölçümü değildir."
               + (" İlk 100 görevle sınırlı." if coverage["truncated"] else ""))
    st.json(graph)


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
