"""Bounded multilingual Wikipedia source lookup, returning auditable URLs."""
from urllib.parse import urlencode
from core.research_http import read_json, urlopen
from core.research_evidence import _wikipedia_title
import re

API_BY_LANGUAGE = {
    "en": "https://en.wikipedia.org/w/api.php",
    "tr": "https://tr.wikipedia.org/w/api.php",
}
TURKISH_MARKERS = set("çğıöşü")
TURKISH_WORDS = {"araştır", "nedir", "nasıl", "için", "kaynak", "yanıt", "cevap", "göre", "üzerine"}
STOP_WORDS = {
    "araştır", "araştırma", "internette", "o", "bu", "şu", "internetten", "webde", "wikipedia",
    "kaynak", "kaynakları", "kaynaklardan", "pasaj", "pasajı", "bul", "bulup",
    "özetle", "özetle", "ver", "göster", "yalnızca", "sadece", "dayandır",
    "dayalı", "yanıtı", "yanıt", "cevabı", "cevap", "nedir", "nasıl", "hakkında",
    "bilgi", "lütfen", "konusunda", "konusundaki", "için", "ile", "ve", "bir",
    "kaynaklarını", "numaralı", "bağlantı", "bağlantılarını", "olarak", "listele", "listeleyin", "doğrulanmış", "pasajlarından", "alınamazsa", "açıkça", "belirt", "bunu",
    "the", "what", "is", "are", "of", "about", "find", "search", "research",
    "wikipedia", "source", "sources", "passage", "cite", "summarize", "only",
    "based", "on", "please", "give", "show", "and", "for", "to", "from", "url", "urlsini", "sini",
}


def _language(query):
    folded = query.casefold()
    if any(char in TURKISH_MARKERS for char in folded):
        return "tr"
    if any(word in TURKISH_WORDS for word in re.findall(r"[a-zA-ZçğıöşüÇĞİÖŞÜ]+", folded)):
        return "tr"
    return "en"


def _topic_query(query):
    query = re.sub(r"https?://\S+", " ", query)
    words = re.findall(r"[\wçğıöşüÇĞİÖŞÜ-]+", query.casefold(), flags=re.UNICODE)
    topic = [word for word in words if word not in STOP_WORDS]
    return " ".join(topic[:10])[:160]


def research_sources(query, limit=3, fetch=None):
    if not isinstance(query, str) or not query.strip():
        return []
    limit = max(1, min(int(limit), 5))
    language = _language(query)
    topic = _topic_query(query) or query.strip()[:160]
    api = API_BY_LANGUAGE[language]
    params = {"action": "query", "generator": "search", "gsrsearch": topic[:160],
              "gsrlimit": limit, "prop": "info", "inprop": "url", "format": "json"}
    url = api + "?" + urlencode(params)
    if fetch is None:
        def fetch(url):
            return read_json(url,max_bytes=1_000_000,timeout=6,user_agent="ResearchAssistant/1.0",open_request=urlopen)
    data = fetch(url)
    query_data = data.get("query", {}) if isinstance(data,dict) else {}
    pages = query_data.get("pages", {}) if isinstance(query_data,dict) else {}
    if not isinstance(pages,dict):
        return []
    results = []
    ranked_pages = sorted((page for page in pages.values() if isinstance(page,dict) and type(page.get("index",999999)) is int), key=lambda page: page.get("index", 999999))
    seen = set()
    host = api.split("/", 3)[2]
    for page in ranked_pages:
        title, source = page.get("title"), page.get("fullurl")
        validated = _wikipedia_title(source)
        if isinstance(title, str) and title.strip() and validated is not None and validated[0]==host:
            if source not in seen:
                seen.add(source)
                results.append({"title": title[:200], "url": source})
    return results[:limit]
