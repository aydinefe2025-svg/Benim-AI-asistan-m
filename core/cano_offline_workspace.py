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
    }
    if _journal_database(owner_key) is not None:
        tools["Kalıcı hata hafızası"]=(render_server_failure_journal,False)
    st.caption("Bu çalışma alanı, seçtiğin işlemi model bağlantısı olmadan yürütür.")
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
    "plan_dependency_resources": (advanced.plan_dependency_resources, [[["a",2,1,1,0],["b",3,1,1,0]],[["a","b"]],2,2,0],
        "Görev: [ad, süre, CPU, RAM, GPU]; öncül/ardıl çiftleri ve kaynak sınırları. Bağımlılıklı yaklaşık plan; otomatik çalıştırma veya optimum garantisi yok."),
    "compare_model_measurements": (advanced.compare_model_measurements, [["c"],[["A","c",1,True,2,1],["A","c",2,True,4,1]],2,100],
        "Aynı vaka kimlikleri ve iki tekrar: [model, vaka, tekrar, doğru, gecikme ms, maliyet]. Bütçe ve asgari yüzde; ölçüm girdileri doğrulanmış model çağrıları değildir."),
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
        args=json.loads(raw,object_pairs_hook=_unique_keys,parse_constant=_reject_constant)
        if type(args) is not list or len(args)!=len(example):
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
