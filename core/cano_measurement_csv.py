"""Provider-free measurement summary for local, consistently unit-labelled CSV data."""
import csv
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import hashlib
from io import StringIO
import json
import re

MAX_BYTES=512_000
MAX_ROWS=10_000
HEADER={"deger,birim":",","value,unit":",","deger;birim":";","value;unit":";"}
PAT={"comma":re.compile(r"[-+]?[0-9]{1,18}(?:\.[0-9]{1,12})?"),
     "semicolon":re.compile(r"[-+]?[0-9]{1,18}(?:[.,][0-9]{1,12})?")}

def _display(number):
    if not number: return "0"
    v=format(number,"f")
    return v.rstrip("0").rstrip(".") if "." in v else v

def summarize_measurements(raw):
    """Compute exact min/max/sum and half-even rounded mean, rejecting invalid rows."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
        raise ValueError("Dosya boş veya boyut sınırını aşıyor.")
    try:
        text=raw.decode("utf-8-sig")
    except UnicodeError as e:
        raise ValueError("Dosya UTF-8 CSV olmalı.") from e
    first=text.splitlines()[0] if text else ""
    if first not in HEADER:
        raise ValueError("Başlık deger,birim veya deger;birim olmalı.")
    delimiter=HEADER[first]
    count=0
    total=Decimal(0)
    high=low=None
    unit=None
    with localcontext() as ctx:
        ctx.prec=64
        try:
            reader=csv.reader(StringIO(text,newline=""),delimiter=delimiter,strict=True)
            next(reader)
            for row in reader:
                count+=1
                if count>MAX_ROWS:
                    raise ValueError("Dosyada 10.000 satırdan fazla ölçüm var.")
                if len(row)!=2:
                    raise ValueError(f"Satır {reader.line_num}: iki sütun gerekli.")
                value,here=(token.strip() for token in row)
                if not PAT["comma" if delimiter=="," else "semicolon"].fullmatch(value):
                    raise ValueError(f"Satır {reader.line_num}: geçerli ondalık değer gerekli.")
                if not 1<=len(here)<=32 or not all(c.isalnum() or c in "%°µμ²³/·^-._*() " for c in here):
                    raise ValueError(f"Satır {reader.line_num}: geçerli birim gerekli.")
                if unit is None:
                    unit=here
                if here!=unit:
                    raise ValueError(f"Satır {reader.line_num}: farklı birimler; hesap durduruldu.")
                number=Decimal(value.replace(",","."))
                total+=number
                low=number if low is None else min(low,number)
                high=number if high is None else max(high,number)
        except csv.Error as e:
            raise ValueError("CSV satırı okunamadı.") from e
        if not count:
            raise ValueError("Ölçüm satırı bulunamadı.")
        mean=(total/count).quantize(Decimal("0.000000000001"),rounding=ROUND_HALF_EVEN)
    return {"schema":"cano.measurement.v1","unit":unit,"count":count,"sum":_display(total),
            "mean":_display(mean),"mean_decimal_places":12,"min":_display(low),"max":_display(high),
            "provider_calls":0,"input_sha256":hashlib.sha256(raw).hexdigest()}

def render_measurement_audit(st,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    key="cano_measure_csv_"+hashlib.sha256(owner_key.encode()).hexdigest()
    with st.form(key,clear_on_submit=False):
        st.caption("Modelsiz ölçüm hesabı: aynı birimde toplam, ortalama ve aralık.")
        st.caption("CSV başlığı: deger,birim veya deger;birim. Ondalık virgül için noktalı virgül kullan.")
        selected=st.file_uploader("CSV dosyasını yükle",type=["csv"])
        pasted=st.text_area("Veya CSV içeriğini yapıştır",max_chars=30000)
        submit=st.form_submit_button("Ölçümleri modelsiz hesapla")
    if not submit:
        return
    if selected is not None and pasted.strip():
        st.warning("Dosya yükleme ya da yapıştırmadan yalnız birini seç.")
        return
    try:
        if selected is not None:
            if selected.size>MAX_BYTES:
                raise ValueError("Dosya boyut sınırını aşıyor.")
            content=selected.getvalue()
        else:
            content=pasted.encode("utf-8")
        r=summarize_measurements(content)
    except ValueError as e:
        st.warning(str(e))
        return
    st.success(f"{r['count']} ölçüm · Toplam: {r['sum']} {r['unit']} · Ortalama: {r['mean']} {r['unit']}.")
    st.caption(f"En düşük: {r['min']} {r['unit']} · En yüksek: {r['max']} {r['unit']} · 0 model çağrısı. Ortalama en çok 12 ondalık basamağa yuvarlanır.")
    st.code(json.dumps(r,ensure_ascii=False,indent=2),language="json")
