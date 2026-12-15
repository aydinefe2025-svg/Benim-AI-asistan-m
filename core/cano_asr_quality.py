"""Explicit multilingual word-error metrics; execution success is not quality approval."""
import re
import unicodedata


def _words(text, *, language=None):
    if language not in (None, "tr", "en"):
        raise ValueError("Unsupported language")
    if type(text) is not str or len(text)>2000:
        raise ValueError("Invalid bounded transcript")
    # Explicit benchmark language governs casing; retain legacy inference only
    # for callers that do not provide a language.
    text=unicodedata.normalize("NFC",text)
    if language == "tr" or (language is None and any(c in text for c in "İıŞşĞğÇçÖöÜü")):
        text=text.translate(str.maketrans({"I":"ı","İ":"i"}))
    return re.findall(r"\w+",text.casefold())


def word_error_counts(reference, hypothesis, *, language=None):
    a,b=_words(reference,language=language),_words(hypothesis,language=language)
    if not a or len(a)>256 or len(b)>512:
        raise ValueError("Invalid bounded word counts")
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):
            current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=current
    return previous[-1],len(a)


def evaluate_pairs(rows):
    if type(rows) not in (tuple,list) or not 1<=len(rows)<=32:
        raise ValueError("Expected 1–32 paired cases")
    seen=set()
    totals={}
    no_regression=True
    for row in rows:
        if type(row) is not dict or set(row)!={"language","reference","baseline","candidate"}:
            raise ValueError("Invalid comparison record")
        language=row["language"]
        if language not in ("tr","en"):
            raise ValueError("Unsupported language")
        key=(language,tuple(_words(row["reference"],language=language)))
        if key in seen:
            raise ValueError("Duplicate reference")
        seen.add(key)
        base,n=word_error_counts(row["reference"],row["baseline"],language=language)
        candidate,_=word_error_counts(row["reference"],row["candidate"],language=language)
        t=totals.setdefault(language,{"baseline_errors":0,"candidate_errors":0,"reference_words":0,"cases":0})
        t["baseline_errors"]+=base
        t["candidate_errors"]+=candidate
        t["reference_words"]+=n
        t["cases"]+=1
        no_regression=no_regression and candidate<=base
    for t in totals.values():
        t["baseline_wer"]=t["baseline_errors"]/t["reference_words"]
        t["candidate_wer"]=t["candidate_errors"]/t["reference_words"]
    gate=(set(totals)=={"tr","en"} and no_regression and all(
        t["candidate_errors"]<t["baseline_errors"] and 5*t["candidate_errors"]<=t["reference_words"]
        for t in totals.values()))
    return {"quality_gate":gate,"no_case_regression":no_regression,"by_language":totals,
            "candidate_errors":sum(t["candidate_errors"] for t in totals.values()),
            "baseline_errors":sum(t["baseline_errors"] for t in totals.values()),
            "reference_words":sum(t["reference_words"] for t in totals.values()),
            "production_approved":False}
