"""Turn an authenticated owner's natural software request into a bounded code job.

The assistant's previous answer is untrusted context, never an authorization
signal. Nothing is queued unless the user explicitly requests implementation.
"""
from __future__ import annotations

import re
import unicodedata


_SECRET = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{16,}|"
    r"postgres(?:ql)?://|-----BEGIN [A-Z ]+PRIVATE KEY)",
    flags=re.IGNORECASE,
)


# Software terms must begin at a word boundary: biology 'ekosistem' is not
# 'sistem', and a genetic 'kodon' is not a source-code change. Turkish
# inflections on common software nouns remain supported.
_SOFTWARE_CONTEXT = re.compile(
    r"\b(?:kod(?!on)|yazilim|uygulama|sohbet|test(?!is)|yurutucu|sistem(?!atik))\w*"
    r"|\b(?:github|render|streamlit|neon|postgresql|web)\b"
    r"|\bgorev\s+kuyrug\w*\b"
)


def _ascii(text):
    value = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in value if not unicodedata.combining(ch)).replace("ı", "i")


def actionable_solution(answer):
    """Only show the implementation action for an apparently concrete code fix."""
    if not isinstance(answer, str) or not answer.strip():
        return False
    if "kalıcı kuyruğa alındı" in answer.casefold():
        return False
    if _SECRET.search(answer):
        return False
    normalized = _ascii(answer)
    # A model explaining it cannot edit code is not proposing a patch.
    # Do not turn such generic explanations into executable code jobs.
    if re.search(r"\b(?:degistiremem|gelistiremem|uygulayamam|yapamam|"
                 r"ekleyemem|olusturamam|erisemem|calistiramam)\b", normalized):
        return False
    # Follow-up approval needs a specific CANO target or source path.
    # A generic solution heading or programming example is not a fix.
    target = re.search(
        r"\bcano\s+(?:web\s+sohbet\w*|uygulama\w*|gorev\s+kuyrug\w*|kod\w*)\b",
        normalized
    )
    path = re.search(
        r"\b(?:(?:core|tests|scripts|pages)/[a-z0-9_./-]+\.(?:py|js|ts|yml|yaml)|app\.py)\b",
        normalized
    )
    defect = re.search(r"\b(?:hata|sorun|baglanti|kuyruk|regresyon|eksik|guvenlik)\w*\b", normalized)
    if not path and not (target and defect):
        return False
    # Match whole imperative words, not prefixes of explanations such as
    # 'ekleyebiliriz' (we can add a memory note) or 'gelistirme' (job status).
    # A plain noun 'test' is not a command; 'test et' is.
    command = re.search(
        r"\b(?:duzelt|ekle|bagla|kur|gelistir|yayimla|yayinla|"
        r"uygula|guncelle|onar)\b|\btest\s+et\b", normalized
    )
    return bool(_SOFTWARE_CONTEXT.search(normalized)) and bool(command)


SELF_DEVELOPMENT_GOAL = (
    "CANO web uygulamasında doğrulanabilir bir yazılım iyileştirmesi yap: "
    "mevcut kod, test ve son gerçek hata kanıtını incele; tek bir küçük "
    "kullanıcı sorunu için başarısız RED testi oluştur, en dar kod "
    "düzeltmesini uygula, GREEN ve regresyon testlerini çalıştır. "
    "GitHub PR/CI makbuzu oluştur; güvenlik kapıları geçmeden "
    "birleştirme veya Render yayını yapma. Aynı görevi kopyalama; "
    "sırları, kullanıcı verisini, onaylı dersleri ve model "
    "ağırlıklarını izinsiz değiştirme. Ölçülebilir fark yoksa "
    "başarı iddiası yerine gerekçeli engel kaydet."
)

OWNER_REPAIR_REQUEST = "CANO engellenen geliştirmeyi yeniden dene"


def infer_code_goal(message, history):
    """A natural CANO action request; preserve old explicit routing unchanged."""
    if not isinstance(message, str):
        return None
    message = message.strip()
    if not 8 <= len(message) <= 1200 or _SECRET.search(message):
        return None
    normalized = " ".join(_ascii(message).replace("’", "'").split())
    if re.match(r"^(?:cano\s+)?(?:kod|gorev|gelistir|yazilim)\s*:", normalized):
        return None  # Existing explicit code or specialist task router owns this.
    if "?" in message or re.search(r"\b(misin|musun|miyiz|miyim)\b", normalized):
        return None
    # An explicit self-development command is a request for one bounded
    # developer job, not an invitation to generate another model-only plan.
    # Keep the goal stable so the persistent queue can deduplicate retries.
    if normalized.rstrip("!.") == _ascii(OWNER_REPAIR_REQUEST):
        return OWNER_REPAIR_REQUEST
    if normalized.rstrip("!.") in {
        "kendini gelistir", "kendini gelistir cano",
        "cano kendini gelistir",
        "cano kendini gelistirmeye devam et",
    }:
        return SELF_DEVELOPMENT_GOAL
    # A direct Turkish owner request such as "Yap artık şu CANO'yu ya"
    # must not silently fall back to ordinary chat. The strictly bounded
    # self-development goal uses the existing owner-scoped queue, cycle
    # deduplication, CI and review gates. Do not interpret research, questions
    # or open-ended assistant text as development consent.
    if re.fullmatch(
        r"yap artik su cano'?yu(?: ya)?"
        r"|(?:artik )?cano'?yu (?:gelistir|tamamla|yap(?: artik)?)",
        normalized.rstrip("!."),
    ):
        return SELF_DEVELOPMENT_GOAL

    # Explicit owner self-development phrasing, not an ordinary research request.
    if re.fullmatch(
        r"(?:dostum |canom )?(?:su )?cano'?yu istedigim kivama getir(?: artik)?",
        normalized.rstrip("!."),
    ):
        return SELF_DEVELOPMENT_GOAL

    # A user's explicit request to fix the immediately preceding *known*
    # provider error is an authorized code task, not another call to the
    # failed text model. Never turn arbitrary assistant output into commands.
    if normalized.rstrip("!.") in {
        "bu sorunu coz cano", "bu sorunu coz", "bu hatayi duzelt cano",
    } and isinstance(history, (list, tuple)):
        from core.provider_failure import MESSAGES
        previous = next(
            (item.get("content", "") for item in reversed(history)
             if isinstance(item, dict) and item.get("role") == "assistant"
             and isinstance(item.get("content"), str)), ""
        )
        category = next(
            (name for name in ("request", "unknown", "response")
             if previous == MESSAGES[name]), None
        )
        if category is not None:
            return (
                "CANO web sohbetindeki doğrulanmış model sağlayıcı hatasını "
                "gerçek kod ve testlerle incele ve düzelt: güvenli hata "
                f"kategorisi {category}. Önce mevcut gerçek günlükleri, "
                "kullandığı model istemcisini ve ilgili API parametrelerini "
                "incele. Repro için başarısız RED testi, en dar güvenli "
                "düzeltme, GREEN ve regresyon testleri, GitHub PR/CI ve "
                "doğrulanmış Render dağıtımı yap. Hatanın gerçek nedenini "
                "kanıtlamadan başarı ilan etme; sırları, kimlik bilgilerini "
                "ve kullanıcı içeriğini loglama veya başka yere gönderme."
            )

    direct = (
        normalized.startswith("cano ")
        and bool(_SOFTWARE_CONTEXT.search(normalized))
        and bool(re.search(
            r"\b(duzelt|gelistir|uygula|kur|onar|yaz|ekle|bagla|test et|guncelle)\b",
            normalized,
        ))
    )
    if direct:
        return message

    followup = re.fullmatch(
        r"(?:cano\s+)?(?:bunu|bu cozumu|onerdigin cozumu|onerini)\s+"
        r"(?:yap|uygula|gerceklestir|koda dok|kodla)"
        r"|(?:tamam|peki)\s+(?:yap|uygula|kodla)"
        r"|(?:cano\s+)?(?:sen\s+)?(?:yap|uygula)\s+(?:artik|o zaman|ozaman)",
        normalized.rstrip(".!"),
    )
    if not followup or not isinstance(history, (list, tuple)):
        return None
    previous = next(
        (item.get("content", "") for item in reversed(history)
         if isinstance(item, dict) and item.get("role") == "assistant"
         and isinstance(item.get("content"), str)),
        "",
    )
    if not actionable_solution(previous):
        return None
    # Bounded, owner-approved context; never copy a secret into the queue.
    goal = ("CANO'nun önerdiği yazılım düzeltmesini gerçekten kodla, test et ve "
            "güvenliyse yayınla: " + previous.strip()[:1000])
    if len(goal) > 1200 or _SECRET.search(goal):
        return None
    return goal
