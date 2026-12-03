"""Compare two explicit keyed measurement CSVs with exact decimal arithmetic."""
import csv
from decimal import Decimal,ROUND_HALF_EVEN,localcontext
import hashlib
from io import StringIO
import json
import re

MAX_BYTES=512_000
MAX_ROWS=10_000
KEY=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}")
NUM=re.compile(r"[-+]?[0-9]{1,18}(?:[.,][0-9]{1,12})?")
HEADER={"id,value,unit":",","id;value;unit":";",
        "kimlik,deger,birim":",","kimlik;deger;birim":";"}

def _number(v,*,comma=True):
    if type(v) is not str or not NUM.fullmatch(v.strip()) or not comma and "," in v:
        raise ValueError("Geçerli ondalık değer gerekli.")
    return Decimal(v.strip().replace(",","."))

def _text(v):
    s=format(v,"f") if v else "0"
    return s.rstrip("0").rstrip(".") if "." in s else s

def _read(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError("CSV boş veya boyut sınırını aşıyor.")
    try: s=raw.decode("utf-8-sig")
    except UnicodeError as e: raise ValueError("CSV UTF-8 olmalı.") from e
    first=s.splitlines()[0] if s else ""
    sep=HEADER.get(first)
    if not sep: raise ValueError("CSV başlığı id,value,unit veya kimlik;deger;birim olmalı.")
    by_id={}
    unit=None
    try:
        rows=csv.reader(StringIO(s,newline=""),delimiter=sep,strict=True)
        next(rows)
        for row in rows:
            if len(by_id)>=MAX_ROWS or len(row)!=3:
                raise ValueError(f"Satır {rows.line_num}: üç sütun ve en çok 10.000 kayıt gerekli.")
            ident,value,here=(v.strip() for v in row)
            if not KEY.fullmatch(ident) or ident in by_id:
                raise ValueError(f"Satır {rows.line_num}: benzersiz kayıt kimliği gerekli.")
            if not 1<=len(here)<=32 or not all(c.isalnum() or c in "%°µμ²³/·^-._*() " for c in here):
                raise ValueError(f"Satır {rows.line_num}: geçerli birim gerekli.")
            if unit is None: unit=here
            if unit!=here:
                raise ValueError(f"Satır {rows.line_num}: birimler karışık.")
            by_id[ident]=_number(value,comma=sep==";")
    except csv.Error as e:
        raise ValueError("CSV satırı okunamadı.") from e
    if not by_id: raise ValueError("CSV'de ölçüm satırı yok.")
    return by_id,unit

def compare_measurements(left,right,tolerance):
    tol=_number(tolerance)
    if tol<0: raise ValueError("Tolerans sıfır veya pozitif olmalı.")
    a,unit_a=_read(left); b,unit_b=_read(right)
    if unit_a!=unit_b: raise ValueError("İki dosyanın birimi aynı olmalı.")
    only_a=sorted(a.keys()-b.keys())
    only_b=sorted(b.keys()-a.keys())
    shared=sorted(a.keys()&b.keys())
    out=[]
    max_delta=None
    mean_signed=mean_absolute=rmse=None
    with localcontext() as ctx:
        ctx.prec=80
        signed_sum=absolute_sum=squared_sum=Decimal(0)
        for key in shared:
            signed=b[key]-a[key]
            delta=abs(signed)
            signed_sum+=signed
            absolute_sum+=delta
            squared_sum+=signed*signed
            max_delta=delta if max_delta is None else max(max_delta,delta)
            if delta>tol:
                out.append({"id":key,"delta":_text(delta)})
        if shared:
            quantum=Decimal("0.000000000001")
            n=len(shared)
            mean_signed=_text((signed_sum/n).quantize(quantum,rounding=ROUND_HALF_EVEN))
            mean_absolute=_text((absolute_sum/n).quantize(quantum,rounding=ROUND_HALF_EVEN))
            rmse=_text((squared_sum/n).sqrt().quantize(quantum,rounding=ROUND_HALF_EVEN))
    return {"schema":"cano.measurement_compare.v1","status":"different" if only_a or only_b or out else "match",
            "unit":unit_a,"tolerance":_text(tol),"matched":len(shared),"within":len(shared)-len(out),
            "outside":len(out),"outliers":out,"only_left":only_a,"only_right":only_b,
            "max_delta":None if max_delta is None else _text(max_delta),
            "left_sha256":hashlib.sha256(left).hexdigest(),"right_sha256":hashlib.sha256(right).hexdigest(),
            "mean_signed_delta":mean_signed,"mean_absolute_delta":mean_absolute,
            "root_mean_square_delta":rmse,"error_decimal_places":12,
            "provider_calls":0}

def _input(upload, pasted):
    if upload is None:
        return pasted.encode("utf-8")
    if pasted.strip():
        raise ValueError("Her taraf için yalnız dosya yükle veya metin yapıştır.")
    if upload.size>MAX_BYTES:
        raise ValueError("CSV dosyası boyut sınırını aşıyor.")
    return upload.getvalue()

def render_measurement_compare(st,*,owner_key=None):
    if not isinstance(owner_key,str) or not owner_key.strip():
        return
    key="cano_compare_csv_"+hashlib.sha256(owner_key.encode()).hexdigest()
    with st.form(key,clear_on_submit=False):
        st.caption("Modelsiz karşılaştırma: aynı birim, benzersiz kayıt kimliği ve mutlak tolerans.")
        left=st.file_uploader("Birinci CSV dosyası",type=["csv"])
        ltxt=st.text_area("Veya birinci CSV'yi yapıştır",max_chars=30000)
        right=st.file_uploader("İkinci CSV dosyası",type=["csv"])
        rtxt=st.text_area("Veya ikinci CSV'yi yapıştır",max_chars=30000)
        tol=st.text_input("Mutlak tolerans (ölçümlerle aynı birimde)",value="0",max_chars=32)
        submit=st.form_submit_button("Ölçümleri modelsiz karşılaştır")
    if not submit: return
    try:
        r=checked_measurement_comparison(_input(left,ltxt),_input(right,rtxt),tol)
    except ValueError as e:
        st.warning(str(e));return
    st.caption("İki bağımsız veri okuma ve hesaplama yöntemi aynı sonucu üretti.")
    if r["status"]=="match":
        st.success(f"Tüm kayıtlar tolerans içinde: {r['matched']} eşleşme.")
    else:
        st.warning(f"{r['outside']} fark tolerans dışında; 1. dosyada {len(r['only_right'])}, "
                   f"2. dosyada {len(r['only_left'])} kayıt eksik.")
    if r["matched"]:
        st.caption(f"Eşleşen kayıtlar için ortalama işaretli fark (2. − 1.): {r['mean_signed_delta']} {r['unit']} · "
                   f"MAE: {r['mean_absolute_delta']} {r['unit']} · RMSE: {r['root_mean_square_delta']} {r['unit']}. "
                   "En çok 12 ondalık basamak; eksik kayıtlar bu hesaplara dahil değildir.")
    else:
        st.caption("Ortak kayıt olmadığından fark istatistikleri hesaplanmadı.")
    trimmed=dict(r,outliers=r["outliers"][:20],only_left=r["only_left"][:20],only_right=r["only_right"][:20])
    st.caption("Önizleme her fark listesinde ilk 20 kaydı gösterir.")
    st.code(json.dumps(trimmed,ensure_ascii=False,indent=2),language="json")
    st.download_button("Karşılaştırma sonucunu indir",data=json.dumps(r,ensure_ascii=False,indent=2),
                       file_name="cano_olcum_karsilastirma.json",mime="application/json",key=key+"_result")


MAX_RECEIPT_BYTES=4_000_000

def _unique_json_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key]=value
    return result

def _reference_ticks(text,decimal_comma=True):
    """Parse bounded decimal text directly into integer picounits."""
    if type(text) is not str:
        raise ValueError("Invalid reference number.")
    text=text.strip()
    sign=-1 if text.startswith("-") else 1
    if text.startswith(("+","-")):
        text=text[1:]
    if decimal_comma:
        text=text.replace(",",".")
    parts=text.split(".")
    if (len(parts)>2 or not 1<=len(parts[0])<=18
            or (len(parts)==2 and not 1<=len(parts[1])<=12)
            or any(not part.isascii() or not part.isdigit() for part in parts)):
        raise ValueError("Invalid reference number.")
    fraction=parts[1] if len(parts)==2 else ""
    return sign*(int(parts[0])*10**12+int(fraction.ljust(12,"0")))

def _reference_records(text,separator):
    """Independent CSV state machine with strict closing-quote handling."""
    fields=[]
    field=[]
    state="start"
    i=0
    while i<len(text):
        char=text[i]
        i+=1
        if state=="quoted":
            if char=='"':
                state="closed"
            else:
                field.append(char)
            continue
        if state=="closed" and char=='"':
            field.append(char)
            state="quoted"
            continue
        if char==separator or char in "\r\n":
            fields.append("".join(field))
            field=[]
            state="start"
            if char!=separator:
                if char=="\r" and i<len(text) and text[i]=="\n":
                    i+=1
                yield fields
                fields=[]
            continue
        if state=="closed":
            raise ValueError("Invalid character after CSV quote.")
        if state=="start" and char=='"':
            state="quoted"
        else:
            field.append(char)
            state="plain"
    if state=="quoted":
        raise ValueError("Unterminated CSV quote.")
    if fields or field or state!="start":
        yield fields+["".join(field)]

def _reference_read(raw):
    """Validate original bytes without the production CSV or Decimal parser."""
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError("Invalid reference CSV size.")
    text=raw.decode("utf-8-sig")
    header=text.splitlines()[0] if text else ""
    sep=HEADER.get(header)
    if not sep:
        raise ValueError("Invalid reference CSV header.")
    records=iter(_reference_records(text,sep))
    next(records)
    result={}
    unit=None
    for row in records:
        if len(row)!=3 or len(result)>=MAX_ROWS:
            raise ValueError("Invalid reference CSV row.")
        ident,number,label=(item.strip() for item in row)
        if (not 1<=len(ident)<=80 or not ident[0].isascii()
                or not ident[0].isalnum() or any(not c.isascii() or
                    not (c.isalnum() or c in "_.:-") for c in ident)
                or ident in result):
            raise ValueError("Invalid reference CSV identifier.")
        if not 1<=len(label)<=32 or any(not(c.isalnum() or c in "%°µμ²³/·^-._*() ") for c in label):
            raise ValueError("Invalid reference unit.")
        if unit is None:
            unit=label
        if label!=unit:
            raise ValueError("Mixed reference units.")
        result[ident]=_reference_ticks(number,decimal_comma=sep==";")
    if not result:
        raise ValueError("Empty reference measurements.")
    return result,unit


def _integer_reference(left,right,tolerance):
    """Separate exact integer arithmetic and independent CSV parsing."""
    from fractions import Fraction
    from math import isqrt
    scale=10**12
    def render(value):
        sign="-" if value<0 else ""
        whole,frac=divmod(abs(value),scale)
        return sign+str(whole)+(f".{frac:012d}".rstrip("0") if frac else "")
    def rounded_root(numerator,denominator):
        lower=isqrt(numerator//denominator)
        # Compare the exact squared value to (lower+1/2)^2.
        midpoint=denominator*(2*lower+1)**2
        actual=4*numerator
        return lower+int(actual>midpoint or (actual==midpoint and lower%2==1))
    tol=_reference_ticks(tolerance)
    if tol<0:
        raise ValueError("Tolerans sıfır veya pozitif olmalı.")
    a,unit_a=_reference_read(left)
    b,unit_b=_reference_read(right)
    if unit_a!=unit_b:
        raise ValueError("İki dosyanın birimi aynı olmalı.")
    only_left=[]
    only_right=[]
    deltas=[]
    outliers=[]
    for key in sorted(set(a)|set(b)):
        if key not in a:
            only_right.append(key)
        elif key not in b:
            only_left.append(key)
        else:
            difference=b[key]-a[key]
            deltas.append(difference)
            if abs(difference)>tol:
                outliers.append({"id":key,"delta":render(abs(difference))})
    n=len(deltas)
    signed=absolute=rms=maximum=None
    if n:
        signed=render(round(Fraction(sum(deltas),n)))
        absolute=render(round(Fraction(sum(map(abs,deltas)),n)))
        rms=render(rounded_root(sum(x*x for x in deltas),n))
        maximum=render(max(map(abs,deltas)))
    return {"schema":"cano.measurement_compare.v1",
            "status":"different" if only_left or only_right or outliers else "match",
            "unit":unit_a,"tolerance":render(tol),"matched":n,
            "within":n-len(outliers),"outside":len(outliers),"outliers":outliers,
            "only_left":only_left,"only_right":only_right,"max_delta":maximum,
            "left_sha256":hashlib.sha256(left).hexdigest(),
            "right_sha256":hashlib.sha256(right).hexdigest(),
            "mean_signed_delta":signed,"mean_absolute_delta":absolute,
            "root_mean_square_delta":rms,"error_decimal_places":12,"provider_calls":0}


def verify_measurement_comparison(left,right,receipt,tolerance):
    """Recompute the receipt using independent integer arithmetic and explicit tolerance.

    This checks reproducibility against supplied bytes, not authorship or
    correctness of the physical reference measurements.
    """
    if type(receipt) is not bytes or not 1<=len(receipt)<=MAX_RECEIPT_BYTES:
        raise ValueError("Invalid receipt size.")
    try:
        saved=json.loads(receipt.decode("utf-8"),object_pairs_hook=_unique_json_object)
        canonical=json.dumps(saved,sort_keys=True,separators=(",",":"),allow_nan=False)
    except (ValueError,RecursionError) as exc:
        raise ValueError("Invalid comparison receipt.") from exc
    expected=_integer_reference(left,right,tolerance)
    if canonical!=json.dumps(expected,sort_keys=True,separators=(",",":"),allow_nan=False):
        raise ValueError("Receipt differs from recomputed result.")
    return {"status":"reproduced","comparison_status":expected["status"],
            "left_sha256":expected["left_sha256"],"right_sha256":expected["right_sha256"],
            "tolerance":expected["tolerance"],"provider_calls":0,
            "verification_method":"integer_exact_v1"}

def checked_measurement_comparison(left,right,tolerance):
    """Publish a comparison only after the independent reference agrees."""
    result=compare_measurements(left,right,tolerance)
    try:
        verify_measurement_comparison(left,right,json.dumps(result,allow_nan=False).encode("utf-8"),tolerance)
    except (ValueError,TypeError,RecursionError) as exc:
        raise ValueError("Bağımsız hesap denetimi başarısız; sonuç yayınlanmadı.") from exc
    return result


def _read_bounded_file(path,limit):
    with open(path,"rb") as stream:
        return stream.read(limit+1)

def main():
    import argparse
    parser=argparse.ArgumentParser(description="Reproduce a CANO measurement comparison receipt offline.")
    for name in ("left","right","receipt","tolerance"):
        parser.add_argument("--"+name,required=True)
    args=parser.parse_args()
    try:
        result=verify_measurement_comparison(_read_bounded_file(args.left,MAX_BYTES),
            _read_bounded_file(args.right,MAX_BYTES),
            _read_bounded_file(args.receipt,MAX_RECEIPT_BYTES),args.tolerance)
    except (ValueError,OSError):
        parser.exit(2,"Comparison receipt not reproduced.\n")
    print(json.dumps(result,sort_keys=True))

if __name__=="__main__":
    main()
