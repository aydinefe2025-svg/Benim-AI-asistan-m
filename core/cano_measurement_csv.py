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

def _median(values):
    ordered=sorted(values)
    n=len(ordered)
    return ordered[n//2] if n%2 else (ordered[n//2-1]+ordered[n//2])/2

def _primary_summary(raw):
    """Compute exact min/max/sum and rounded mean and sample spread."""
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
    sum_squares=Decimal(0)
    values=[]
    high=low=None
    unit=None
    with localcontext() as ctx:
        # At most 30 significant input digits and 10,000 measurements;
        # 80 digits preserve the squared sums and cancellation in n*sum(x²)-sum(x)².
        ctx.prec=80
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
                sum_squares+=number*number
                values.append(number)
                low=number if low is None else min(low,number)
                high=number if high is None else max(high,number)
        except csv.Error as e:
            raise ValueError("CSV satırı okunamadı.") from e
        if not count:
            raise ValueError("Ölçüm satırı bulunamadı.")
        quantum=Decimal("0.000000000001")
        mean=(total/count).quantize(quantum,rounding=ROUND_HALF_EVEN)
        median=_median(values)
        mad=_median([abs(value-median) for value in values])
        sample_stddev=mean_standard_error=None
        if count>1:
            variance=(count*sum_squares-total*total)/(count*(count-1))
            sample_stddev=_display(variance.sqrt().quantize(quantum,rounding=ROUND_HALF_EVEN))
            mean_standard_error=_display((variance/count).sqrt().quantize(quantum,rounding=ROUND_HALF_EVEN))
    return {"schema":"cano.measurement.v1","unit":unit,"count":count,"sum":_display(total),
            "mean":_display(mean),"mean_decimal_places":12,"min":_display(low),"max":_display(high),
            "sample_stddev":sample_stddev,"mean_standard_error":mean_standard_error,
            "spread_decimal_places":12,
            "median":_display(median),"median_absolute_deviation":_display(mad),
            "provider_calls":0,"input_sha256":hashlib.sha256(raw).hexdigest()}


def _reference_summary(raw):
    """Reconstruct every statistic with rational/integer arithmetic, independently of Decimal."""
    from fractions import Fraction
    from math import isqrt
    from statistics import median
    from core.cano_measurement_compare import _reference_records, _reference_ticks
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError("Invalid reference CSV size.")
    text=raw.decode("utf-8-sig")
    header=text.splitlines()[0] if text else ""
    sep=HEADER.get(header)
    if not sep:
        raise ValueError("Invalid reference header.")
    rows=iter(_reference_records(text,sep))
    next(rows)
    values=[]
    unit=None
    for row in rows:
        if len(row)!=2 or len(values)>=MAX_ROWS:
            raise ValueError("Invalid reference row.")
        value,label=(item.strip() for item in row)
        if not 1<=len(label)<=32 or any(not(c.isalnum() or c in "%°µμ²³/·^-._*() ") for c in label):
            raise ValueError("Invalid reference unit.")
        if unit is None:
            unit=label
        if unit!=label:
            raise ValueError("Mixed reference units.")
        values.append(Fraction(_reference_ticks(value,decimal_comma=sep==";"),1))
    n=len(values)
    if not n:
        raise ValueError("Empty reference measurements.")
    total=sum(values)
    center=total/n
    mid=median(values)
    mad=median([abs(v-mid) for v in values])
    def render(ticks):
        # The exact median/MAD may need up to two extra decimal places.
        digits=Fraction(ticks)*100
        if digits.denominator!=1:
            raise ValueError("Unexpected reference precision.")
        k=digits.numerator
        whole,tail=divmod(abs(k),10**14)
        return ("-" if k<0 else "")+str(whole)+(f".{tail:014d}".rstrip("0") if tail else "")
    def sqrt_round(q):
        lower=isqrt(q.numerator//q.denominator)
        threshold=Fraction((2*lower+1)**2,4)
        return lower+int(q>threshold or (q==threshold and lower%2==1))
    sd=se=None
    if n>1:
        variance=sum((v-center)**2 for v in values)/(n-1)
        sd=render(sqrt_round(variance))
        se=render(sqrt_round(variance/n))
    return {"schema":"cano.measurement.v1","unit":unit,"count":n,
            "sum":render(total),"mean":render(round(center)),"mean_decimal_places":12,
            "min":render(min(values)),"max":render(max(values)),
            "sample_stddev":sd,"mean_standard_error":se,"spread_decimal_places":12,
            "median":render(mid),"median_absolute_deviation":render(mad),
            "provider_calls":0,"input_sha256":hashlib.sha256(raw).hexdigest()}

def summarize_measurements(raw):
    """Return a summary only when both calculation paths agree."""
    result=_primary_summary(raw)
    try:
        expected=_reference_summary(raw)
        if json.dumps(result,sort_keys=True,allow_nan=False)!=json.dumps(expected,sort_keys=True,allow_nan=False):
            raise ValueError("Summary disagreement.")
    except (ValueError,TypeError,RecursionError) as exc:
        raise ValueError("Bağımsız ölçüm özeti denetimi başarısız; sonuç yayınlanmadı.") from exc
    return result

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
    if r["sample_stddev"] is None:
        st.caption("Standart sapma ve ortalamanın standart hatası için en az iki ölçüm gerekli.")
    else:
        st.caption(f"Örneklem standart sapması: {r['sample_stddev']} {r['unit']} · "
                   f"Ortalamanın standart hatası: {r['mean_standard_error']} {r['unit']}. "
                   "Standart hata bağımsız ölçümler varsayar; cihaz belirsizliği veya güven aralığı değildir.")
    st.caption(f"Medyan: {r['median']} {r['unit']} · Medyan mutlak sapma (MAD): "
               f"{r['median_absolute_deviation']} {r['unit']}. "
               "Aykırı değerlere daha dayanıklı özet; hiçbir ölçüm çıkarılmadı.")
    st.code(json.dumps(r,ensure_ascii=False,indent=2),language="json")
