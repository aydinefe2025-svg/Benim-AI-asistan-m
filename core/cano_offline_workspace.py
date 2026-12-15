import sqlite3
"""One explicitly selected provider-free tool at a time in the verified owner panel."""
import hashlib
import json
from pathlib import Path

from core.cano_offline_lesson import render_offline_lesson, render_approved_knowledge_graph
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
        "Gelişmiş motorlar":(render_advanced_workspace,True),
        "Onaylı bilgi grafiği":(render_approved_knowledge_graph,True),
        "Modelsiz başarı ölçümü":(render_offline_retrieval_benchmark,True),
        "Motor işlem zinciri":(render_bounded_workflow,True),
        "Görsel dosya analizi":(render_image_upload,True),
        "Referans görsel eşleştirme":(render_reference_upload,True),
    }
    if _browser_reader_enabled(owner_key):
        tools["Salt okunur tarayıcı"]=(render_browser_reader,True)
    if _owner_tool_enabled(owner_key,"CANO_LOCAL_STEP_ENABLED"):
        tools["Yerel STEP katısı"]=(render_local_step,True)
    if _owner_tool_enabled(owner_key,"CANO_LOCAL_CAD_ENABLED"):
        tools["Yerel STL üretimi"]=(render_local_cad,True)
    if _local_asr_dir(owner_key) is not None:
        tools["Yerel konuşma tanıma"]=(render_local_transcription,True)
    if _local_voice_executable(owner_key) is not None:
        tools["Yerel ses üretimi"]=(render_local_voice,True)
    if _local_vision_dir(owner_key) is not None:
        tools["Yerel nesne sınıflandırma"]=(render_local_semantic_vision,True)
    if _journal_database(owner_key) is not None:
        tools["Kalıcı hata hafızası"]=(render_server_failure_journal,False)
    st.caption("Bu çalışma alanı, seçtiğin işlemi dış model servisine bağlanmadan yürütür.")
    label=st.selectbox("Modelsiz çalışma alanı",list(tools),key="cano_offline_tool_"+scope)
    if label not in tools:
        return
    render,agent_specific=tools[label]
    if agent_specific:
        render(st,colony,selected,owner_key=owner_key)
    else:
        render(st,owner_key=owner_key)

from core import cano_advanced_toolkit as advanced

_ADVANCED_TOOLS = {
    "solve_linear": (advanced.solve_linear, [3, 2, 7],
        "Doğrusal denklem: [a, b, c], a*x+b=c. Kesin kesir."),
    "solve_linear_system": (advanced.solve_linear_system, [[[2,1],[1,-1]],[7,2]],
        "Kare tamsayı katsayı matrisi ve sağ taraf; en çok 16 bilinmeyen. Kesin kesirlerle çözüm ve tutarlılık sınıflaması."),
    "simulate_heat_1d": (advanced.simulate_heat_1d, [40,400,100,100],
        "Hücreler, zaman adımları, binde yayınım katsayısı, binde süre. Sinüs başlangıç profili ve sıfır sınırları; analitik hata ve kararlılık oranı. Boyutsuz doğrulama örneği, genel CFD değildir."),
    "simulate_composite_heat_2d": (advanced.simulate_composite_heat_2d, [[[100,0],[100,0]],[[1000,3000],[1000,3000]],[[1000,2000],[1000,2000]],10,10,10,1,[[0,0],[0,0]],0,20],
        "Sıcaklık, binde W/(m K) iletkenlik ve J/(m³ K) ısı kapasitesi matrisleri; dx/dy mm, süre ms, adım. İsteğe bağlı W/m³ ısı kaynak matrisi, binde W/(m² K) dış taşınım katsayısı ve ortam sıcaklığı. 7 eski veya 10 genişletilmiş argüman; enerji bilançosu ve kararlılık denetimi."),
    "simulate_heat_field_2d": (advanced.simulate_heat_field_2d, [[[100,0],[0,0]],1,1,1000,100,1],
        "İki boyutlu yalıtılmış ısı alanı: sıcaklık matrisi, dx/dy mm, binde mm²/s yayınım, milisaniye süre, adım. Sabit malzeme, kaynak ve akış yok; kararlılık ve ortalama sıcaklık korunumu denetlenir."),
    "synthesize": (advanced.synthesize, [[["basinc","kaynak-a","10"],["basinc","kaynak-b","11"]]],
        "İddia, kaynak ve değer üçlüleri. Kaynak uyuşması doğruluk kanıtı değildir."),
    "select_model": (advanced.select_model, [[["model-a",9,10,50,1]],1,80],
        "Ölçüm satırları: [model, doğru, toplam, gecikme ms, maliyet]; bütçe ve asgari başarı yüzdesi. Gerçek model çağrısı yapılmaz."),
    "simulate_cooling": (advanced.simulate_cooling, [100,20,50,3],
        "Başlangıç, ortam sıcaklığı, adım başına yüzde, adım sayısı. Basit ayrık ısıl model; CFD değildir."),
    "diagnose": (advanced.diagnose, [{"storage":True,"network":False}],
        "Bileşen: doğru/yanlış kontrol sonuçları. Teşhis listesi; otomatik onarım yapmaz."),
    "optimize_integer": (advanced.optimize_integer, [12,-5,10],
        "Hedef, alt ve üst tamsayı sınırları. Kare hata en aza indirilir."),
    "optimize_portfolio": (advanced.optimize_portfolio, [[["a",6,9],["b",5,8],["c",5,8]],10],
        "Adaylar: [kimlik, tamsayı maliyet, tamsayı değer]; toplam bütçe. En çok 100 aday ve 20.000 bütçe birimi. Kesin optimum; eşitlikte düşük maliyet ve kimlik sırası. Satın alma veya görev başlatmaz."),
    "knowledge_path": (advanced.knowledge_path, [[["a","b"],["b","c"]],"a","c"],
        "Yönlü kenarlar, başlangıç ve hedef. En kısa bağlantı; nedensellik kanıtı değildir."),
    "plan_resources": (advanced.plan_resources, [[["a",2,3],["b",2,3]],3,4],
        "Görev: ad, CPU, RAM; toplam CPU ve RAM bütçeleri. Plan üretir, görev başlatmaz."),
    "rank_inventions": (advanced.rank_inventions, [[["a",3,4,5],["b",5,4,4]]],
        "Aday: ad, uygulanabilirlik, değer, güvenlik (0–5). Puanlar kullanıcı girdisidir."),
    "record_failure": (advanced.record_failure, [{"motor:timeout":1},"motor","timeout"],
        "Önceki sayımlar, bileşen, hata türü. Yeni harita döner; kalıcı kayıt oluşturmaz."),
    "audit_hypotheses": (advanced.audit_hypotheses, [[["x","s1","mm",10,12]],[["A","x","mm",11,13],["B","x","mm",0,2]]],
        "Ölçümler: [vaka,kaynak,birim,alt,üst]; tahminler: [hipotez,vaka,birim,alt,üst]. Çelişki, belirsizlik ve ayırt edici ölçüm önerisi; bağımsız doğrulama değildir."),
    "audit_evidence_intervals": (advanced.audit_evidence_intervals, [[["basinc","s1","Pa",9,11],["basinc","s2","Pa",10,12]]],
        "İddia, kaynak, birim, alt ve üst tamsayı sınırları. Ortak aralık veya çelişki; kaynak doğruluğunu ve bağımsızlığını kanıtlamaz."),
    "interval_difference": (advanced.interval_difference, [[10,12],[3,5]],
        "Aynı birimde iki kapalı tamsayı aralığı. Farkın güvenli alt/üst sınırı; olasılık hesabı değildir."),
    "causal_hypothesis_path": (advanced.causal_hypothesis_path, [[["isi","gerilme","s1"],["gerilme","catlak","s2"]],"isi","catlak"],
        "Önerilen yönlü bağlantılar ve kaynak etiketleri. Çevrim reddedilir; yol, nedensellik kanıtı değildir."),
    "pareto_front": (advanced.pareto_front, [[["a",3,9,4],["b",5,11,2],["c",4,8,5]],6,5],
        "Adaylar: [ad, maliyet, değer, risk]; en yüksek maliyet/risk. Baskın olmayan seçenekler, otomatik seçim veya çalıştırma yok."),
    "design_factorial_experiment": (advanced.design_factorial_experiment, [[["sicaklik",20,40],["hiz",1,3]],3,42],
        "Faktörler: [ad, düşük, yüksek], tekrar ve rastgelelik tohumu. En çok 6 faktör/10 blok. Deney planı; deney yürütülmez."),
    "validate_affine_twin": (advanced.validate_affine_twin, [[["a",0,1],["b",1,3]],[["c",2,5],["d",3,8]],1],
        "Eğitim ve ayrı doğrulama satırları: [ölçüm kimliği, x, y]; azami mutlak hata sınırı. Kesin doğrusal kalibrasyon; fiziksel dijital ikiz sertifikası değildir."),
    "assess_task_readiness": (advanced.assess_task_readiness, [[["a","accepted",0,0],["b","pending",5,0]],[["a","b"]],0],
        "Görevler [kimlik,durum,öncelik 0–100,son tarih Unix saniyesi veya 0], öncül/ardıl çiftleri, gözlem zamanı. Yalnız accepted öncül açar; başarısız/iptal/süresi dolan öncüller engel olur. En çok 64 görev/256 kenar. Plan incelemesi; yürütme izni veya gerçek durum doğrulaması değildir."),
    "plan_dependency_resources": (advanced.plan_dependency_resources, [[["a",2,1,1,0],["b",3,1,1,0]],[["a","b"]],2,2,0],
        "Görev: [ad, süre, CPU, RAM, GPU]; öncül/ardıl çiftleri ve kaynak sınırları. Bağımlılıklı yaklaşık plan; otomatik çalıştırma veya optimum garantisi yok."),
    "compare_model_measurements": (advanced.compare_model_measurements, [["c"],[["A","c",1,True,2,1],["A","c",2,True,4,1]],2,100],
        "Aynı vaka kimlikleri ve iki tekrar: [model, vaka, tekrar, doğru, gecikme ms, maliyet]. Bütçe ve asgari yüzde; ölçüm girdileri doğrulanmış model çağrıları değildir."),
    "sequence_neighbor": (advanced.sequence_neighbor, [["kes","ölç","birleştir"],"birleştir","before"],
        "Açıkça verilen adım sırası, hedef ve before/after. Bilinmeyen veya sınırdaki hedef için tahmin yapmaz."),
    "resolve_structured_decision": (advanced.resolve_structured_decision, [{"temperature":92},[["dur","temperature",">",80],["çalış","temperature","<=",80]]],
        "Girdi olguları ve [sonuç,olgu kimliği,karşılaştırma,beklenen] kuralları. Eksik olgu veya çelişkili eşleşmede karar vermez; işlem başlatmaz."),
    "recognize_image_template": (advanced.recognize_image_template, ["iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNIAQAAZgBleqDGkgAAAABJRU5ErkJggg==",[["referans","iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNIAQAAZgBleqDGkgAAAABJRU5ErkJggg=="]],50,"bright",5,5],
        "Sorgu ve [etiket,base64 PNG/JPEG] referansları (1–16); eşik, ön plan, azami uzaklık ve asgari ayrım yüzdesi. Kırpılmış silüet ve en-boy oranı; belirsiz/bilinmeyen sonuç verebilir. Genel nesne tanıma değildir."),
    "analyze_small_image": (advanced.analyze_small_image, ["iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNIAQAAZgBleqDGkgAAAABJRU5ErkJggg=="],
        "Küçük PNG/JPEG base64 metni; en fazla 512×512 ve 15.000 karakter. Piksel parlaklığı ve histogram; nesne tanıma veya OCR değildir."),
}


def _unique_keys(pairs):
    result = {}
    for k,v in pairs:
        if k in result:
            raise ValueError("Duplicate JSON key")
        result[k] = v
    return result


def _reject_constant(value):
    raise ValueError("Invalid JSON constant")


# Deliberately smaller than the complete UI tool registry. Only pure, bounded
# calculations; never dynamically import a module or dispatch an unknown name.
_WORKFLOW_TOOLS = frozenset({
    "solve_linear", "interval_difference", "audit_evidence_intervals",
    "optimize_integer", "diagnose", "knowledge_path", "pareto_front", "synthesize",
    "solve_linear_system", "validate_affine_twin", "compare_model_measurements",
    "assess_task_readiness", "sequence_neighbor", "resolve_structured_decision",
    "plan_dependency_resources", "design_factorial_experiment",
    "simulate_cooling", "select_model", "optimize_portfolio", "plan_resources",
    "rank_inventions", "record_failure", "audit_hypotheses", "causal_hypothesis_path",
    "simulate_heat_1d", "simulate_heat_field_2d", "simulate_composite_heat_2d",
})
_WORKFLOW_EXAMPLE = [
    {"id":"first","tool":"interval_difference","args":[[10,12],[3,5]]},
    {"id":"second","tool":"interval_difference","args":[{"ref":"first","field":"difference"},[1,2]]},
]


def run_bounded_workflow(raw):
    """Evaluate an explicitly supplied chain of pure calculations in memory."""
    import re
    if type(raw) is not str or not 1 <= len(raw) <= 16000:
        raise ValueError("Invalid workflow size")
    try:
        from core.research_http import parse_bounded_json
        steps=parse_bounded_json(raw)
    except (ValueError,RecursionError) as exc:
        raise ValueError("Invalid workflow JSON") from exc
    if type(steps) is not list or not 1 <= len(steps) <= 8:
        raise ValueError("Expected one to eight steps")
    seen=set()
    for step in steps:
        if type(step) is not dict or set(step)!={"id","tool","args"}:
            raise ValueError("Invalid step schema")
        name,action,args=step["id"],step["tool"],step["args"]
        if (type(name) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",name)
                or name in seen or type(action) is not str or action not in _WORKFLOW_TOOLS):
            raise ValueError("Invalid step or action")
        valid_arities = (7, 10) if action == "simulate_composite_heat_2d" else (len(_ADVANCED_TOOLS[action][1]),)
        if type(args) is not list or len(args) not in valid_arities:
            raise ValueError("Invalid step arguments")
        for arg in args:
            if type(arg) is dict and "ref" in arg:
                if (set(arg) not in ({"ref"},{"ref","field"})
                        or type(arg["ref"]) is not str or arg["ref"] not in seen
                        or ("field" in arg and (type(arg["field"]) is not str
                            or not 1 <= len(arg["field"]) <= 80))):
                    raise ValueError("Invalid backward reference")
        seen.add(name)
    results={}
    receipt={"steps":[],"provider_calls":0}
    for step in steps:
        args=[]
        for arg in step["args"]:
            if type(arg) is dict and "ref" in arg:
                value=results[arg["ref"]]
                if "field" in arg:
                    if type(value) is not dict or arg["field"] not in value:
                        raise ValueError("Reference field unavailable")
                    value=value[arg["field"]]
                args.append(value)
            else:
                args.append(arg)
        try:
            result=_ADVANCED_TOOLS[step["tool"]][0](*args)
            # Normalize tuples to JSON lists and reject nonfinite output.
            result=json.loads(json.dumps(result,allow_nan=False))
            results[step["id"]]=result
            receipt["steps"].append({"id":step["id"],"tool":step["tool"],"result":result})
            if len(json.dumps(receipt,ensure_ascii=False).encode("utf-8"))>64000:
                raise ValueError("Workflow output exceeds size limit")
        except (ValueError,TypeError,RecursionError,OverflowError) as exc:
            raise ValueError("Workflow step rejected") from exc
    return receipt



def parse_model_workflow_request(message):
    """Only an explicit CANO calistir command enters the tool planner."""
    import re
    if not isinstance(message, str):
        return None
    match = re.fullmatch(r"\s*CANO\s+(?:çalıştır|calistir)\s*:\s*(.*)", message,
                         flags=re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else None


def run_model_workflow(goal, planner):
    """One model-generated plan followed by actual bounded computation."""
    if not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 1200:
        raise ValueError("Workflow goal must contain 1 to 1200 characters")
    if not callable(planner):
        raise TypeError("Planner must be callable")
    catalog = {
        name: {"example_args": _ADVANCED_TOOLS[name][1],
               "description": _ADVANCED_TOOLS[name][2]}
        for name in sorted(_WORKFLOW_TOOLS)
    }
    system = (
        "You are CANO's bounded calculation tool planner. Return ONLY a JSON "
        "array of one to eight steps, each with exactly id, tool, args. "
        "Use only the named tools and the user's explicitly provided inputs. "
        "Do not invent missing measurements or claim results. "
        "Return [] if no tool fits or information is missing. "
        "For a previous output use a backward reference object with ref and "
        "optionally field. Tool catalog (example_args are examples, not defaults):\n"
        + json.dumps(catalog, ensure_ascii=False)
    )
    raw = planner(system, goal.strip())
    if not isinstance(raw, str) or len(raw) > 16000:
        raise ValueError("Invalid model workflow")
    raw = raw.strip()
    if raw.startswith("```json\n") and raw.endswith("\n```"):
        raw = raw[8:-4].strip()
    receipt = run_bounded_workflow(raw)
    receipt["plan"] = json.loads(raw, object_pairs_hook=_unique_keys,
                                 parse_constant=_reject_constant)
    receipt["provider_calls"] = 1
    return receipt


def render_bounded_workflow(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_workflow_"+scope
    st.caption("En fazla 8 açıkça tanımlanmış salt hesaplama adımı. Önceki sonuçlara ref/field ile eriş. İzinli motorlar: "+", ".join(sorted(_WORKFLOW_TOOLS)))
    with st.form(key):
        raw=st.text_area("İşlem zinciri JSON",value=json.dumps(_WORKFLOW_EXAMPLE,ensure_ascii=False,indent=2),max_chars=16000,key=key+"_input")
        submit=st.form_submit_button("İşlem zincirini çalıştır")
    if not submit:
        return
    try:
        receipt=run_bounded_workflow(raw)
    except (ValueError,TypeError,RecursionError,OverflowError):
        st.error("İşlem zinciri reddedildi. Sonuç yayımlanmadı; motor, girdi ve başvuru sınırlarını kontrol et.")
        return
    st.json(receipt)


def _upload_size(upload):
    size=getattr(upload,"size",None)
    if type(size) is not int or not 1 <= size <= 1048576:
        raise ValueError("Invalid upload size")
    return size


def _upload_bytes(upload):
    size=_upload_size(upload)
    data=upload.getvalue()
    if type(data) is not bytes or len(data)!=size:
        raise ValueError("Upload size mismatch")
    return data


def analyze_uploaded_image(upload, *, geometry=False, threshold=128, polarity="bright", min_area=1):
    """Trusted upload boundary; validate declared and actual size before decode."""
    data=_upload_bytes(upload)
    if geometry:
        return advanced.analyze_image_geometry(data, threshold, polarity, min_area)
    return advanced.analyze_image_bytes(data)


def recognize_uploaded_templates(query, references, threshold, polarity, max_distance_pct, min_margin_pct):
    """Match caller-selected files in memory; filenames are labels, never paths."""
    if type(references) not in (list,tuple) or not 1 <= len(references) <= 16:
        raise ValueError("Expected 1 to 16 reference uploads")
    total=_upload_size(query)
    seen=set()
    for reference in references:
        label=getattr(reference,"name",None)
        if (type(label) is not str or not 1 <= len(label) <= 128
                or label != label.strip() or not label.isprintable()
                or "/" in label or chr(92) in label or label.startswith(".")
                or not label.lower().endswith((".png",".jpg",".jpeg"))
                or label in seen):
            raise ValueError("Invalid or duplicate reference filename")
        seen.add(label)
        total+=_upload_size(reference)
    if total>8*1048576:
        raise ValueError("Combined image upload exceeds limit")
    return advanced.recognize_image_template(
        _upload_bytes(query),[(r.name,_upload_bytes(r)) for r in references],
        threshold,polarity,max_distance_pct,min_margin_pct)


def render_reference_upload(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_reference_"+scope
    st.caption("Bir sorgu ve 1–16 referans PNG/JPEG yükle; referans adları etiket olur. Her dosya en fazla 1 MiB, toplam 8 MiB, 512×512 piksel. Silüet eşleştirme; genel nesne tanıma değildir.")
    with st.form(key):
        query=st.file_uploader("Sorgu görseli",type=["png","jpg","jpeg"],key=key+"_query")
        refs=st.file_uploader("Referans görselleri",type=["png","jpg","jpeg"],accept_multiple_files=True,key=key+"_refs")
        threshold=st.number_input("Parlaklık eşiği",min_value=0,max_value=255,value=128,step=1,key=key+"_threshold")
        polarity=st.selectbox("Ön plan",["bright","dark"],key=key+"_polarity")
        distance=st.number_input("En büyük uzaklık (%)",min_value=0,max_value=100,value=5,step=1,key=key+"_distance")
        margin=st.number_input("En küçük ayrım (%)",min_value=1,max_value=100,value=5,step=1,key=key+"_margin")
        submit=st.form_submit_button("Referanslarla eşleştir")
    if not submit:
        return
    try:
        result=recognize_uploaded_templates(query,refs,threshold,polarity,distance,margin)
    except (ValueError,TypeError,OSError,AttributeError):
        st.error("Görseller okunamadı veya dosya/biçim sınırı aşıldı.")
        return
    st.json(result)


def render_image_upload(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_image_"+scope
    st.caption("En fazla 1 MiB ve 512×512 piksel, tek kare PNG/JPEG. Piksel parlaklığı ve isteğe bağlı eşik tabanlı geometri; OCR veya anlamsal nesne tanıma değildir.")
    with st.form(key):
        upload=st.file_uploader("Görsel dosyası",type=["png","jpg","jpeg"],key=key+"_file")
        geometry=st.checkbox("Geometrik bölgeleri ölç",value=False,key=key+"_geometry")
        threshold=st.number_input("Parlaklık eşiği",min_value=0,max_value=255,value=128,step=1,key=key+"_threshold")
        polarity=st.selectbox("Ön plan",["bright","dark"],key=key+"_polarity")
        min_area=st.number_input("En küçük bölge (piksel)",min_value=1,max_value=262144,value=1,step=1,key=key+"_min_area")
        submit=st.form_submit_button("Görseli modelsiz analiz et")
    if not submit:
        return
    try:
        result=analyze_uploaded_image(upload,geometry=geometry,threshold=threshold,polarity=polarity,min_area=min_area)
    except (ValueError,TypeError,OSError,AttributeError):
        st.error("Görsel okunamadı veya boyut/biçim sınırı aşıldı.")
        return
    st.json(result)


def render_advanced_workspace(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    prefix="cano_advanced_"+scope
    action=st.selectbox("Gelişmiş motor",list(_ADVANCED_TOOLS),key=prefix+"_action")
    if action not in _ADVANCED_TOOLS:
        return
    fn,example,description=_ADVANCED_TOOLS[action]
    st.caption(description)
    st.caption("Bu araçlar modelsiz, sınırlı ve deterministiktir. Örnek girdiyi düzenleyebilirsin.")
    with st.form(prefix+"_"+action):
        raw=st.text_area("JSON argümanları",value=json.dumps(example,ensure_ascii=False),
                         max_chars=16000,key=prefix+"_input_"+action)
        run=st.form_submit_button("Motoru modelsiz çalıştır")
    if not run:
        return
    try:
        if type(raw) is not str or not raw.strip() or len(raw)>16000:
            raise ValueError("Invalid input size")
        from core.research_http import parse_bounded_json
        args=parse_bounded_json(raw)
        if type(args) is not list or (len(args)!=len(example) and not
                (action=="simulate_composite_heat_2d" and len(args)==7)):
            raise ValueError("Invalid argument list")
        result=fn(*args)
    except (ValueError,TypeError,RecursionError,OverflowError):
        st.error("Geçersiz girdi. Örnek JSON biçimini ve motor sınırlarını kontrol et.")
        return
    st.json({"action":action,"result":result,"provider_calls":0})


def _journal_database(owner_key):
    """No generic credential fallback and no user-supplied connection URL."""
    import os
    import re
    from urllib.parse import urlsplit
    if (not isinstance(owner_key,str)
            or not re.fullmatch(r"oidc_[0-9a-f]{64}",owner_key)
            or os.environ.get("CANO_OWNER_PROOF_MODE")!="required"):
        return None
    url=os.environ.get("MEMORY_DATABASE_URL","")
    try:
        parsed=urlsplit(url)
        if (parsed.scheme not in ("postgresql","postgres")
                or parsed.username!="memory_runtime_app" or not parsed.hostname
                or not parsed.path.strip("/")):
            return None
    except ValueError:
        return None
    return url


def render_server_failure_journal(st,*,owner_key=None):
    url=_journal_database(owner_key)
    if url is None:
        return
    prefix="cano_server_journal_"+hashlib.sha256(owner_key.encode("utf-8")).hexdigest()
    st.caption("Hesaba özel sunucu hafızası. Kayıtlar yalnızca açıkça gönderildiğinde eklenir; silme, model veya onarım işlemi başlatılmaz.")
    show=st.button("Kayıtları oku",key=prefix+"_read")
    with st.form(prefix+"_append"):
        event_id=st.text_input("Benzersiz olay kimliği",max_chars=80,key=prefix+"_event")
        component=st.text_input("Bileşen",max_chars=80,key=prefix+"_component")
        reason=st.text_input("Hata türü",max_chars=80,key=prefix+"_reason")
        append=st.form_submit_button("Hata kaydını ekle")
    if not (show or append):
        return
    try:
        journal=advanced.PostgresFailureJournal(url,owner_key=owner_key)
        result=journal.record(event_id,component,reason) if append else journal.counts()
    except Exception:
        # Never expose DSN, DB exception details, credentials, or private rows.
        st.error("Hafıza işlemi doğrulanamadı. Hesap, yapılandırma veya olay kimliğini kontrol et.")
        return
    st.json({"result":result,"provider_calls":0})


# Opt-in server operator configuration only. Never accept a model directory
# from the upload or from a user-editable widget.
from threading import Lock
# Process-local admission gate for RAM-intensive optional engines.
# This is not a cross-process or distributed resource quota.
_HEAVY_LOCAL_RUNTIME_LOCK = Lock()
_LOCAL_VISION_LOCK = _HEAVY_LOCAL_RUNTIME_LOCK


def _local_vision_dir(owner_key):
    import os
    import re
    if (type(owner_key) is not str or not re.fullmatch(r"oidc_[0-9a-f]{64}",owner_key)
            or os.environ.get("CANO_OWNER_PROOF_MODE")!="required"
            or os.environ.get("CANO_LOCAL_VISION_ENABLED")!="1"):
        return None
    value=os.environ.get("CANO_LOCAL_VISION_MODEL_DIR","")
    if not value:
        return None
    try:
        directory=Path(value)
        if not directory.is_absolute() or not directory.is_dir():
            return None
        return directory
    except (ValueError,OSError):
        return None


def render_local_semantic_vision(st,colony,selected,*,owner_key=None):
    directory=_local_vision_dir(owner_key)
    if directory is None:
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_semantic_vision_"+scope
    st.caption("Yerel ImageNet sınıflandırıcısı: PNG/JPEG, en fazla 1 MiB ve 512×512 piksel. Skorlar kalibre edilmiş olasılık değildir; genel görsel muhakeme değildir. Görüntü dış model servisine gönderilmez.")
    with st.form(key):
        upload=st.file_uploader("Sınıflandırılacak görsel",type=["png","jpg","jpeg"],key=key+"_file")
        score=st.number_input("En düşük model skoru (%)",min_value=0,max_value=100,value=60,step=1,key=key+"_score")
        margin=st.number_input("En düşük skor farkı (%)",min_value=1,max_value=100,value=15,step=1,key=key+"_margin")
        submit=st.form_submit_button("Yerel modeli çalıştır")
    if not submit:
        return
    if not _LOCAL_VISION_LOCK.acquire(blocking=False):
        st.error("Yerel sınıflandırıcı başka bir işlem yürütüyor.")
        return
    try:
        from core.cano_semantic_vision import classify_image
        raw=_upload_bytes(upload)
        result=classify_image(raw,model_dir=directory,min_score_pct=score,min_margin_pct=margin)
    except Exception:
        st.error("Yerel sınıflandırma reddedildi. Dosya sınırlarını ve kurulum durumunu kontrol et.")
        return
    finally:
        _LOCAL_VISION_LOCK.release()
    st.json(result)


_LOCAL_VOICE_LOCK=Lock()


def _local_voice_executable(owner_key):
    import os
    import re
    if (type(owner_key) is not str or not re.fullmatch(r"oidc_[0-9a-f]{64}",owner_key)
            or os.environ.get("CANO_OWNER_PROOF_MODE")!="required"
            or os.environ.get("CANO_LOCAL_VOICE_ENABLED")!="1"):
        return None
    value=os.environ.get("CANO_LOCAL_VOICE_EXECUTABLE","")
    if not value:
        return None
    try:
        path=Path(value)
        if (not path.is_absolute() or not path.is_file()
                or path.name.lower() not in {"espeak-ng","espeak-ng.exe","espeak","espeak.exe"}):
            return None
        return path
    except (ValueError,OSError):
        return None


def render_local_voice(st,colony,selected,*,owner_key=None):
    executable=_local_voice_executable(owner_key)
    if executable is None:
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    _render_local_voice(st, executable=executable, scope=scope)


def _render_local_voice(st, *, executable, scope):
    key="cano_local_voice_"+scope
    st.caption("Yerel Türkçe/İngilizce ses sentezi; en fazla 500 karakter. Metin dış model servisine gönderilmez. Konuşma tanıma değildir.")
    with st.form(key):
        text=st.text_area("Seslendirilecek metin",max_chars=500,key=key+"_text")
        language=st.selectbox("Dil",["tr","en"],key=key+"_lang")
        speed=st.number_input("Konuşma hızı",min_value=100,max_value=220,value=160,step=10,key=key+"_speed")
        submit=st.form_submit_button("Yerel sesi üret")
    if not submit:
        return
    _play_local_voice(st, text, language, speed, executable=executable)


def _play_local_voice(st, text, language, speed, *, executable):
    if not _LOCAL_VOICE_LOCK.acquire(blocking=False):
        st.error("Ses motoru başka bir işlem yürütüyor.")
        return
    try:
        from core.cano_local_voice import synthesize,inspect_wav,validate_request
        text,language,speed=validate_request(text,language,speed)
        raw=synthesize(text,language,speed,executable=executable)
        metadata=inspect_wav(raw)
    except Exception:
        st.error("Yerel ses üretilemedi. Metin sınırlarını ve motor kurulumunu kontrol et.")
        return
    finally:
        _LOCAL_VOICE_LOCK.release()
    st.audio(raw,format="audio/wav")
    st.json(metadata)


def render_chat_reply_voice(st, *, owner_key=None, messages=()):
    """Explicitly read the current assistant reply through configured local TTS."""
    executable = _local_voice_executable(owner_key)
    if executable is None or not isinstance(messages, (list, tuple)) or not messages:
        return
    latest = messages[-1]
    if not isinstance(latest, dict) or latest.get("role") != "assistant":
        return
    text = latest.get("content")
    if not isinstance(text, str) or not text.strip():
        return
    text = text.strip()
    prefix_only = len(text) > 500
    # The action and controls change identity when either owner or reply changes.
    scope = hashlib.sha256(json.dumps([owner_key, "chat-read-aloud-v1", text]).encode()).hexdigest()
    language = st.selectbox("Yanıt seslendirme dili", ("tr", "en"), key="cano_read_lang_"+scope)
    label = "İlk 500 karakteri seslendir" if prefix_only else "Son yanıtı seslendir"
    if prefix_only:
        st.caption("Uzun yanıtın yalnızca ilk 500 karakteri okunacak.")
    if st.button(label, key="cano_read_reply_"+scope):
        _play_local_voice(st, text[:500], language, 160, executable=executable)


_LOCAL_ASR_LOCK=_HEAVY_LOCAL_RUNTIME_LOCK


def _owner_tool_enabled(owner_key,setting):
    import os
    import re
    return (type(owner_key) is str and re.fullmatch(r"oidc_[0-9a-f]{64}",owner_key) is not None
            and os.environ.get("CANO_OWNER_PROOF_MODE")=="required"
            and os.environ.get(setting)=="1")


def _local_asr_route(owner_key,language):
    """Only operator-approved directories; never fall back to a weaker model."""
    import os
    if not _owner_tool_enabled(owner_key,"CANO_LOCAL_ASR_ENABLED") or language not in ("tr","en"):
        return None
    def configured_path(name):
        value=os.environ.get(name,"")
        if not value:
            return None
        try:
            p=Path(value)
            return p if p.is_absolute() and p.is_dir() else None
        except (ValueError,OSError):
            return None
    profile=os.environ.get("CANO_LOCAL_ASR_PROFILE","tiny")
    if profile=="tiny":
        p=configured_path("CANO_LOCAL_ASR_MODEL_DIR")
        return (p,"tiny") if p is not None else None
    if profile in ("bilingual","turbo_bilingual"):
        small=configured_path("CANO_LOCAL_ASR_SMALL_DIR")
        turkish_profile="turbo" if profile=="turbo_bilingual" else "medium"
        turkish=configured_path("CANO_LOCAL_ASR_TURBO_DIR" if turkish_profile=="turbo" else "CANO_LOCAL_ASR_MEDIUM_DIR")
        if small is None or turkish is None or small.resolve()==turkish.resolve():
            return None
        return (turkish,turkish_profile) if language=="tr" else (small,"small")
    return None


def _local_asr_dir(owner_key):
    route=_local_asr_route(owner_key,"tr")
    return route[0] if route else None


def render_local_cad(st,colony,selected,*,owner_key=None):
    if not _owner_tool_enabled(owner_key,"CANO_LOCAL_CAD_ENABLED"):
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_local_cad_"+scope
    st.caption("Milimetre cinsinden dikdörtgen kutu katısı. Kapalı üçgen ağ; genel CAD tasarımı veya üretim onayı değildir.")
    with st.form(key):
        x=st.number_input("X (mm)",min_value=0.001,max_value=10000.0,value=10.0,key=key+"_x")
        y=st.number_input("Y (mm)",min_value=0.001,max_value=10000.0,value=20.0,key=key+"_y")
        z=st.number_input("Z (mm)",min_value=0.001,max_value=10000.0,value=30.0,key=key+"_z")
        submit=st.form_submit_button("STL üret")
    if not submit:
        return
    try:
        from core.cano_local_cad import export_box_stl
        raw=export_box_stl(x,y,z)
    except (ValueError,TypeError,OverflowError):
        st.error("Geçersiz katı ölçüsü.")
        return
    st.json({"triangles":12,"dimensions_mm":[x,y,z],"analytic_volume_mm3":x*y*z,
             "sha256":hashlib.sha256(raw).hexdigest(),"manufacturing_certified":False})
    st.download_button("STL indir",data=raw,file_name="cano-box.stl",mime="model/stl",key=key+"_download",on_click="ignore")


def render_local_transcription(st,colony,selected,*,owner_key=None):
    directory=_local_asr_dir(owner_key)
    if directory is None:
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    _render_local_transcription(st, owner_key=owner_key, scope=scope)


def _render_local_transcription(st, *, owner_key, scope, microphone=False):
    key="cano_local_asr_"+scope
    st.caption("Yalnızca 0,1–30 saniye, mono 16 kHz 16 bit PCM WAV; yerel Türkçe/İngilizce tahmini transkripsiyon. Çıktı doğrulanmış alıntı veya çalıştırılacak komut değildir. Kritik sözcükleri insan doğrulamalıdır.")
    with st.form(key):
        recording = None
        if microphone and callable(getattr(st, "audio_input", None)):
            recording = st.audio_input("Mikrofonla konuş", sample_rate=16000, key=key+"_mic")
        upload=st.file_uploader("WAV dosyası",type=["wav"],key=key+"_audio")
        language=st.selectbox("Dil",["tr","en"],key=key+"_language")
        submit=st.form_submit_button("Konuşmayı yazıya çevir")
    if not submit:
        return
    if recording is not None and upload is not None:
        st.error("Mikrofon kaydı veya WAV dosyasından yalnızca birini seçin.")
        return
    upload = recording if recording is not None else upload
    if not _LOCAL_ASR_LOCK.acquire(blocking=False):
        st.error("Konuşma tanıma motoru meşgul.")
        return
    try:
        from core.cano_local_transcription import decode_pcm,transcribe,validate_language
        raw=_upload_bytes(upload)
        decode_pcm(raw)
        validate_language(language)
        route=_local_asr_route(owner_key,language)
        if route is None:
            raise ValueError("Local ASR route unavailable")
        model_dir,profile=route
        result=(transcribe(raw,language,model_dir=model_dir) if profile=="tiny"
                else transcribe(raw,language,model_dir=model_dir,profile=profile))
    except Exception:
        st.error("Yerel transkripsiyon reddedildi. WAV biçimi ve kurulum durumunu kontrol et.")
        return
    finally:
        _LOCAL_ASR_LOCK.release()
    if microphone:
        st.text(result["text"])
    st.json(result)


def render_studio_voice(st, *, owner_key=None):
    """Main-pane access to existing local host engines, independent of colony setup."""
    asr_available = _local_asr_dir(owner_key) is not None
    executable = _local_voice_executable(owner_key)
    if not asr_available and executable is None:
        return
    scope = hashlib.sha256(json.dumps([owner_key, "studio-voice-v1"]).encode()).hexdigest()
    with st.expander("Sesli iletişim", expanded=False):
        st.caption("Ses işlemleri CANO'nun kurulu olduğu makinede yapılır. "
                   "Mikrofon kaydı bu makineye aktarılır; bulut dil modeli çağrılmaz. "
                   "Tanınan metin otomatik komut veya sohbet mesajı olarak gönderilmez.")
        if asr_available:
            _render_local_transcription(st, owner_key=owner_key, scope=scope, microphone=True)
        if executable is not None:
            _render_local_voice(st, executable=executable, scope=scope)


_LOCAL_STEP_LOCK=_HEAVY_LOCAL_RUNTIME_LOCK


def render_local_step(st,colony,selected,*,owner_key=None):
    if not _owner_tool_enabled(owner_key,"CANO_LOCAL_STEP_ENABLED"):
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_local_step_"+scope
    st.caption("Gerçek CAD katısı: kutu, içi boş veya dolu silindir, küre, koni ve kesik koni; ölçüler mm. STEP dışa aktarımı ve geometrik geri okuma, fiziksel üretim onayı değildir.")
    # Outside the form so geometry-specific labels and defaults update before submit.
    specs={
        "box":("Kutu",("X (mm)","Y (mm)","Z (mm)"),(10.0,20.0,30.0)),
        "tube":("İçi boş silindir",("Dış yarıçap (mm)","İç yarıçap (mm)","Boy (mm)"),(10.0,5.0,20.0)),
        "cylinder":("Dolu silindir",("Yarıçap (mm)","Boy (mm)"),(5.0,20.0)),
        "sphere":("Küre",("Yarıçap (mm)",),(5.0,)),
        "cone":("Koni",("Taban yarıçapı (mm)","Boy (mm)"),(5.0,20.0)),
        "frustum":("Kesik koni",("Taban yarıçapı (mm)","Üst yarıçap (mm)","Boy (mm)"),(10.0,5.0,20.0)),
    }
    kind=st.selectbox("Katı türü",list(specs),format_func=lambda v:specs[v][0],key=key+"_kind")
    _,labels,defaults=specs[kind]
    with st.form(key+"_"+kind):
        params=[st.number_input(label,min_value=0.001,max_value=10000.0,value=default,key=key+"_"+kind+str(i))
                for i,(label,default) in enumerate(zip(labels,defaults))]
        submit=st.form_submit_button("STEP üret")
    if not submit:
        return
    if not _LOCAL_STEP_LOCK.acquire(blocking=False):
        st.error("Yerel CAD motoru meşgul.")
        return
    try:
        from core.cano_local_solid import validate_solid,export_step
        metadata=validate_solid(kind,params)
        raw=export_step(kind,params)
    except Exception:
        st.error("STEP üretimi reddedildi. Ölçüleri ve yerel CAD motoru kurulumunu kontrol et.")
        return
    finally:
        _LOCAL_STEP_LOCK.release()
    st.json(dict(metadata,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),provider_calls=0))
    st.download_button("STEP indir",data=raw,file_name="cano-solid.step",mime="model/step",key=key+"_download",on_click="ignore")


_BROWSER_READER_LOCK=_HEAVY_LOCAL_RUNTIME_LOCK


def _browser_reader_enabled(owner_key):
    import os
    return (_owner_tool_enabled(owner_key,"CANO_BROWSER_READER_ENABLED")
            and os.environ.get("CANO_BROWSER_ISOLATED_RUNTIME")=="1")


def render_browser_reader(st,colony,selected,*,owner_key=None):
    if not _browser_reader_enabled(owner_key):
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    key="cano_browser_reader_"+scope
    st.caption("Yalnızca izinli herkese açık kaynaklar. İçerik dış ağ erişimi ve sayfa betikleri kapalı tarayıcıda okunur; hesap işlemi, form gönderme veya kaynak iddiası doğrulaması değildir.")
    with st.form(key):
        source=st.selectbox("Kaynak",["iana","rfc6455"],format_func=lambda x:{"iana":"IANA ayrılmış alan adları","rfc6455":"RFC 6455 WebSocket standardı"}[x],key=key+"_source")
        expand_details=st.checkbox("Açılır bölümleri oku (en fazla 20)",value=False,key=key+"_details")
        submit=st.form_submit_button("Sayfayı oku")
    if not submit or not _browser_reader_enabled(owner_key):
        return
    if not _BROWSER_READER_LOCK.acquire(blocking=False):
        st.error("Yerel tarayıcı meşgul.")
        return
    try:
        from core.cano_browser_reader import read_public_page
        result=read_public_page(source,expand_details=True) if expand_details else read_public_page(source)
    except Exception:
        st.error("Sayfa okunamadı. Yerel izole tarayıcı ve kaynak erişimini kontrol et.")
        return
    finally:
        _BROWSER_READER_LOCK.release()
    st.json(result)


def render_offline_retrieval_benchmark(st,colony,selected,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    scope=hashlib.sha256(json.dumps([owner_key,str(Path(colony.path).resolve()),selected]).encode()).hexdigest()
    st.caption("Kendi etiketlediğin görevlerde tam eşleşme ve doğru çekimserliği ölçer. "
               "Genel zekâ, model eğitimi veya bağımsız doğruluk kanıtı değildir.")
    with st.form("cano_retrieval_benchmark_"+scope):
        raw=st.text_area("JSON test listesi (1–100 görev)",max_chars=65536,
            placeholder='[{"task":"Örnek görev","expected_status":"no_match"}]')
        submit=st.form_submit_button("Modelsiz başarıyı ölç")
    if not submit:
        return
    try:
        from core.research_http import parse_bounded_json
        from core.cano_offline_lesson import benchmark_offline_retrieval
        if len(raw.encode("utf-8"))>65536:
            raise ValueError("Benchmark byte limit")
        result=benchmark_offline_retrieval(colony,selected,parse_bounded_json(raw))
    except (OSError,ValueError,TypeError,RuntimeError,sqlite3.Error):
        st.error("Geçerli, tekrarsız ve etiketli bir JSON test listesi gerekli.")
        return
    st.json(result)
