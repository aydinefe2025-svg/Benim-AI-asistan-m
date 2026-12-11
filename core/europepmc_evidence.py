"""Bounded retrieval of *actual* Europe PMC research texts for a known DOI.

Only fixed Europe PMC and NCBI public API endpoints are contacted, with no user-derived URL.
The returned excerpt demonstrates that text was retrieved; it never certifies
the paper's truth or verifies the model's specific claims.
"""
from __future__ import annotations

from core.research_http import parse_bounded_json
from html.parser import HTMLParser
import re
import xml.etree.ElementTree as ET
from xml.parsers import expat
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.error import URLError, HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler


BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest/"
NCBI_ID = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?"
NCBI_OAI = "https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?"
DOI = re.compile(r"^10\.\d{4,9}/[A-Za-z0-9._;()/:+\-]{1,180}$", re.I)
PMC_ID = re.compile(r"^PMC[0-9]{1,14}$")
MAX_BYTES = 1_500_000


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fixed_host_fetch(url):
    """Refuse redirects and limit size; never follow article-supplied links."""
    ncbi = url.startswith((NCBI_ID, NCBI_OAI))
    if not url.startswith(BASE) and not ncbi:
        raise ValueError("Unexpected evidence host")
    req = Request(url, headers={"User-Agent": "CANO-Source-Evidence/1.0",
                                "Accept": "application/json, application/xml"})
    full_text = re.fullmatch(r"PMC[0-9]{1,14}/fullTextXML", url[len(BASE):]) is not None
    attempts = 1 if ncbi else 2
    timeout = 20 if ncbi else (45 if full_text else 30)
    for attempt in range(attempts):
        try:
            with build_opener(_NoRedirect).open(req, timeout=timeout) as response:
                if response.geturl() != url or response.status != 200:
                    raise ValueError("Unexpected evidence response")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise ValueError("Unsupported evidence encoding")
                declared = response.headers.get("Content-Length")
                if declared is not None and not 1 <= int(declared) <= MAX_BYTES:
                    raise ValueError("Invalid evidence content length")
                data = response.read(MAX_BYTES + 1)
                if not data or (declared is not None and len(data) != int(declared)):
                    raise ValueError("Incomplete evidence response")
        except (TimeoutError, URLError) as exc:
            timed_out = isinstance(exc, TimeoutError) or (
                isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError))
            if not timed_out or attempt + 1 == attempts:
                raise
            continue
        if len(data) > MAX_BYTES:
            raise ValueError("Remote evidence too large")
        return data


def _localname(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _complete_excerpt(text, limit=900):
    excerpt = " ".join(text.split())[:limit]
    if len(excerpt) == limit:
        boundary = max(excerpt.rfind(". "), excerpt.rfind(".\n"))
        if boundary >= limit - 160:
            excerpt = excerpt[:boundary + 1]
    return excerpt


class _StructuredAbstract(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections = []
        self.heading = ""
        self.parts = []
        self.in_heading = False

    def handle_starttag(self, tag, attrs):
        if tag.casefold() in {"h1", "h2", "h3", "h4", "strong", "b"}:
            if self.parts:
                self._flush()
            self.in_heading = True

    def handle_endtag(self, tag):
        if tag.casefold() in {"h1", "h2", "h3", "h4", "strong", "b"}:
            self.heading = " ".join(self.parts).strip()
            self.parts = []
            self.in_heading = False
        elif tag.casefold() in {"p", "div", "br", "li"}:
            self._flush()

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())

    def close(self):
        super().close()
        self._flush()

    def _flush(self):
        text = " ".join(self.parts).strip()
        if text:
            self.sections.append((self.heading, text))
        self.parts = []
        self.heading = ""


def _abstract_excerpt(raw):
    if not isinstance(raw, str) or not raw.strip():
        return ""
    parser = _StructuredAbstract()
    parser.feed(raw[:MAX_BYTES])
    parser.close()
    priorities = ("results", "outcome", "methods", "design", "eligibility",
                  "conclusion", "objective", "background")
    sections = sorted(parser.sections, key=lambda item: next(
        (index for index, word in enumerate(priorities)
         if word in item[0].casefold()), len(priorities)))
    if not sections:
        return ""
    selected = []
    for title, text in sections:
        passage = (title + ": " if title else "") + text
        remaining = 900 - sum(map(len, selected))
        if remaining <= 0:
            break
        selected.append(passage[:remaining])
    return _complete_excerpt(" ".join(selected))


def _parse_source_xml(raw, *, allow_jats_doctype=True):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_BYTES:
        raise ValueError("Invalid source document")
    # JATS articles commonly declare an external DTD. Validate the actual
    # XML syntax (including UTF-16) before building a tree; never load that
    # DTD or permit internal subsets/entity declarations.
    parser = expat.ParserCreate()
    depth = 0
    def start_element(name, attrs):
        nonlocal depth
        depth += 1
        if depth > 128:
            raise ValueError("Source XML exceeds nesting limit")
    def end_element(name):
        nonlocal depth
        depth -= 1
    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    def check_doctype(name, system_id, public_id, has_internal_subset):
        if not allow_jats_doctype or name != "article" or not system_id or has_internal_subset:
            raise ValueError("Unsupported XML document type")
    def reject_entity(*args):
        raise ValueError("Unsupported XML entity declaration")
    parser.StartDoctypeDeclHandler = check_doctype
    parser.EntityDeclHandler = reject_entity
    parser.ExternalEntityRefHandler = reject_entity
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        raise ValueError("Invalid source XML") from exc
    # ElementTree does not resolve external DTDs. Unknown entities still
    # fail parsing rather than being fetched or silently substituted.
    return ET.fromstring(raw)


def _xml_excerpt(raw, query="", *, expected_doi=None):
    document = _parse_source_xml(raw)
    if expected_doi is not None:
        # Examine the article's own metadata, not DOIs in citations,
        # related articles, or references. An explicit conflict invalidates
        # the downloaded full text even when search metadata matched.
        article_ids = {
            "".join(node.itertext()).strip().casefold()
            for front in document if _localname(front.tag) == "front"
            for meta in front if _localname(meta.tag) == "article-meta"
            for node in meta if _localname(node.tag) == "article-id"
            and node.get("pub-id-type", "").casefold() == "doi"
        }
        if article_ids and article_ids != {expected_doi.casefold()}:
            raise ValueError("Full-text DOI conflicts with requested publication")
    budget = 900
    selected = []

    def clean(node):
        return " ".join("".join(node.itertext()).split())

    abstracts = [el for el in document.iter() if _localname(el.tag) == "abstract"]
    sections = []
    for abstract in abstracts:
        for child in list(abstract):
            name = _localname(child.tag)
            if name not in {"sec", "abstract-sec"}:
                continue
            title = next((clean(node) for node in child.iter()
                          if _localname(node.tag) == "title"), "")
            passage = " ".join(clean(node) for node in child.iter()
                               if _localname(node.tag) in {"p", "label"})
            if not passage:
                passage = clean(child)
            if passage:
                sections.append((title, passage))

    # Prefer the abstract's actual results and methods to the article's opening
    # introduction. The first paragraphs of a long paper rarely answer the task.
    priorities = ("results", "outcome", "methods", "design", "eligibility",
                  "conclusion", "data source", "objective")
    sections.sort(key=lambda item: next(
        (index for index, word in enumerate(priorities)
         if word in item[0].casefold()), len(priorities)))
    if any("result" in title.casefold() for title, _ in sections):
        sections = [(title, passage) for title, passage in sections
                    if any(word in title.casefold() for word in priorities)]
    for title, passage in sections:
        labeled = (title + ": " if title else "") + passage
        if len(labeled) <= budget - sum(map(len, selected)):
            selected.append(labeled)
        elif not selected:
            selected.append(labeled[:budget])
            break
        if sum(map(len, selected)) >= budget:
            break

    # If the abstract is unstructured or short, use query-relevant passages
    # from the article body, including limitations and evidence confidence.
    bodies = [el for el in document.iter() if _localname(el.tag) == "body"]
    query_words = {word.casefold() for word in re.findall(r"[\w-]{4,}", query)}
    aliases = set()
    if query_words.intersection({"walking", "jogging", "yürüyüş", "yuruyus", "koşu", "kosu"}):
        aliases.update(("walking or jogging", "walking/jogging", "running"))
    if query_words.intersection({"certainty", "confidence", "güven", "guven", "bias", "yanlılık", "yanlilik"}):
        aliases.update(("cinema", "low confidence", "very low", "risk of bias", "blinding"))
    if query_words.intersection({"düzeltme", "düzeltmesinin", "duzeltme",
                                 "duzeltmesinin", "correction", "corrected",
                                 "standart", "standard"}):
        aliases.update(("effects for each arm were instead standardised",
                        "effects for each arm were instead standardized",
                        "standard deviation at baseline",
                        "did not lead to material changes",
                        "material changes in the findings"))
    body_paragraphs = []
    if bodies:
        for node in bodies[0].iter():
            if _localname(node.tag) != "p":
                continue
            passage = clean(node)
            if not passage:
                continue
            folded = passage.casefold()
            score = sum(1 for word in query_words if word in folded)
            score += 2 * sum(1 for phrase in aliases if phrase in folded)
            if any(word in folded for word in ("results", "sample size", "participants")):
                score += 1
            if score:
                body_paragraphs.append((score, passage))
    body_paragraphs.sort(key=lambda item: item[0], reverse=True)
    if not selected and bodies and not body_paragraphs:
        body_paragraphs = [
            (0, clean(node)) for node in bodies[0].iter()
            if _localname(node.tag) == "p" and clean(node)
        ]
    for _, passage in body_paragraphs:
        if any(passage[:100] in old or old[:100] in passage for old in selected):
            continue
        remaining = budget - sum(map(len, selected))
        if remaining <= 30:
            break
        selected.append(passage[:remaining])

    text = _complete_excerpt(" ".join(selected), budget)
    if not text:
        raise ValueError("No readable article paragraphs")
    return text


def _ncbi_full_text(doi, get, query, base, *, expected_pmcid=None):
    """Independent DOI-to-PMC mapping and licensed JATS, never a cached pass."""
    mapping = get(NCBI_ID + urlencode({"ids": doi, "idtype": "doi", "format": "json"}))
    if not isinstance(mapping, (bytes, bytearray)) or len(mapping) > MAX_BYTES:
        raise ValueError("Invalid NCBI identifier response")
    decoded = parse_bounded_json(mapping)
    if not isinstance(decoded, dict):
        raise ValueError("Invalid NCBI identifier response")
    records = decoded.get("records")
    if not isinstance(records, list) or len(records) != 1:
        raise ValueError("Unverified PMC identifier")
    record = records[0]
    if (not isinstance(record, dict) or not isinstance(record.get("doi"), str)
            or record["doi"].casefold() != doi or not isinstance(record.get("pmcid"), str)
            or not PMC_ID.fullmatch(record["pmcid"])):
        raise ValueError("NCBI DOI mapping mismatch")
    pmcid = record["pmcid"]
    if expected_pmcid is not None and pmcid != expected_pmcid:
        raise ValueError("Independent PMC identifier conflicts with primary metadata")
    identifier = "oai:pubmedcentral.nih.gov:" + pmcid[3:]
    raw = get(NCBI_OAI + urlencode({"verb": "GetRecord", "identifier": identifier,
                                   "metadataPrefix": "pmc"}))
    envelope = _parse_source_xml(raw, allow_jats_doctype=False)
    ns = "{http://www.openarchives.org/OAI/2.0/}"
    if envelope.tag != ns + "OAI-PMH" or envelope.find(ns + "error") is not None:
        raise ValueError("NCBI full text unavailable")
    found = envelope.findall(f"{ns}GetRecord/{ns}record")
    if len(found) != 1:
        raise ValueError("Unexpected NCBI record count")
    header = found[0].find(ns + "header")
    if (header is None or header.get("status") == "deleted"
            or header.findtext(ns + "identifier") != identifier):
        raise ValueError("NCBI record identity mismatch")
    metadata = found[0].find(ns + "metadata")
    if metadata is None or len(metadata) != 1 or _localname(metadata[0].tag) != "article":
        raise ValueError("NCBI article unavailable")
    article = metadata[0]
    metas = [m for front in article if _localname(front.tag) == "front"
             for m in front if _localname(m.tag) == "article-meta"]
    if len(metas) != 1:
        raise ValueError("NCBI article metadata missing")
    ids = {"".join(n.itertext()).strip().casefold() for n in metas[0]
           if _localname(n.tag) == "article-id" and n.get("pub-id-type") == "doi"}
    if ids != {doi}:
        raise ValueError("NCBI article DOI mismatch")
    titles = [" ".join("".join(t.itertext()).split()) for group in metas[0]
              if _localname(group.tag) == "title-group"
              for t in group if _localname(t.tag) == "article-title"]
    if len(titles) != 1 or not titles[0] or not any(_localname(n.tag) == "body" for n in article):
        raise ValueError("NCBI full article missing")
    excerpt = _xml_excerpt(ET.tostring(article, encoding="utf-8"), query, expected_doi=doi)
    return dict(base, title=titles[0][:200], url="https://pmc.ncbi.nlm.nih.gov/articles/" + pmcid + "/",
                status="full_text_excerpt", excerpt=excerpt)


def _fallback_eligible(exc):
    # Temporary upstream service failures permit an independently checked
    # public source. Authentication/authorization and not-found do not.
    if isinstance(exc, HTTPError):
        return exc.code in (429, 500, 502, 503, 504)
    return isinstance(exc, TimeoutError) or (
        isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError))


def read_publication_evidence(doi, *, fetch=None, query=""):
    """Return a bounded source excerpt with evidence type and non-verified flag."""
    if (not isinstance(doi, str) or doi != doi.strip()
            or not DOI.fullmatch(doi) or ".." in doi or "//" in doi):
        raise ValueError("Invalid DOI")
    doi = doi.lower()
    get = fetch or _fixed_host_fetch
    when = datetime.now(timezone.utc).isoformat(timespec="seconds")
    canonical = "https://doi.org/" + doi
    base = {"doi": doi, "title": "", "url": canonical, "status": "not_found",
            "excerpt": "", "claim_verified": False, "accessed_at": when}
    search = BASE + "search?" + urlencode({
        "query": "DOI:" + doi, "format": "json", "pageSize": 3,
        "resultType": "core",
    })
    try:
        raw = get(search)
    except (TimeoutError, URLError) as exc:
        if not _fallback_eligible(exc):
            raise
        return _ncbi_full_text(doi, get, query, base)
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_BYTES:
        raise ValueError("Invalid API response")
    result = parse_bounded_json(raw)
    if not isinstance(result, dict) or not isinstance(result.get("resultList", {}), dict):
        raise ValueError("Unexpected Europe PMC data")
    hits = result.get("resultList", {}).get("result", [])
    if not isinstance(hits, list):
        raise ValueError("Unexpected Europe PMC data")
    match = next((item for item in hits
                  if isinstance(item, dict)
                  and isinstance(item.get("doi"), str)
                  and item["doi"].casefold() == doi), None)
    if match is None:
        return base
    title = match.get("title")
    base["title"] = " ".join(title.split())[:200] if isinstance(title, str) else ""
    pmcid = match.get("pmcid")
    if (match.get("isOpenAccess") == "Y" and match.get("inEPMC") == "Y"
            and isinstance(pmcid, str) and PMC_ID.fullmatch(pmcid)):
        url = BASE + pmcid + "/fullTextXML"
        try:
            excerpt = _xml_excerpt(get(url), query=query, expected_doi=doi)
        except (TimeoutError, URLError) as exc:
            if _fallback_eligible(exc):
                try:
                    return _ncbi_full_text(doi, get, query, base, expected_pmcid=pmcid)
                except (OSError, ValueError, ET.ParseError):
                    # Do not promote an abstract or conflicting identity to full text.
                    pass
        except (OSError, ValueError, ET.ParseError):
            # The abstract is a separate, weaker form of evidence.
            pass
        else:
            base.update({"url": "https://europepmc.org/articles/" + pmcid,
                         "status": "full_text_excerpt", "excerpt": excerpt})
            return base
    abstract = match.get("abstractText")
    if isinstance(abstract, str) and abstract.strip():
        cleaned = _abstract_excerpt(abstract)
        # Abstract may contain XML markup, and is never treated as full text.
        if cleaned:
            base.update({"status": "abstract_excerpt", "excerpt": cleaned})
            return base
    base["status"] = "metadata_only"
    return base

