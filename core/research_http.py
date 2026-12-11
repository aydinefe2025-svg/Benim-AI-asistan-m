"""Fixed public JSON endpoint transport: no redirects or unlimited body reads."""
import json
import math
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request

_ENDPOINTS = frozenset((
    "https://api.crossref.org/works",
    "https://en.wikipedia.org/w/api.php",
    "https://tr.wikipedia.org/w/api.php",
))

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def urlopen(request, *, timeout):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)

def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate metadata JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Nonfinite metadata JSON number")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite metadata JSON number")
    return number


def _validate_depth(value, depth=0):
    if depth > 64:
        raise ValueError("Metadata JSON exceeds nesting limit")
    if isinstance(value, dict):
        for child in value.values():
            _validate_depth(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _validate_depth(child, depth + 1)


def read_json(url, *, max_bytes, timeout, user_agent, open_request=urlopen):
    parsed = urlsplit(url)
    endpoint = parsed.scheme + "://" + parsed.netloc + parsed.path
    if endpoint not in _ENDPOINTS or parsed.fragment or not parsed.query:
        raise ValueError("Public JSON endpoint not allowed")
    request = Request(url, headers={"User-Agent":user_agent, "Accept":"application/json"})
    with open_request(request, timeout=timeout) as response:
        headers = getattr(response,"headers",{})
        if headers.get("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Unsupported metadata encoding")
        declared = headers.get("Content-Length")
        if declared is not None and not 1 <= int(declared) <= max_bytes:
            raise ValueError("Metadata response exceeds byte limit")
        raw = response.read(max_bytes+1)
        if not 1 <= len(raw) <= max_bytes:
            raise ValueError("Metadata response exceeds byte limit")
        if declared is not None and len(raw)!=int(declared):
            raise ValueError("Incomplete metadata response")
        if response.geturl()!=url:
            raise ValueError("Unexpected metadata endpoint")
        return parse_bounded_json(raw)


def parse_bounded_json(raw):
    """Strict decoding for already byte-bounded public metadata."""
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant, parse_float=_finite_float)
    except RecursionError as exc:
        raise ValueError("Metadata JSON exceeds nesting limit") from exc
    _validate_depth(data)
    return data
