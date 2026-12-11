"""Explicit read-only public page inspection. No arbitrary URLs or external browser actions.

Optional Chromium runtime. Use only in an isolated, credential-free worker with
a functioning browser sandbox. Source HTML is fetched once by a bounded client;
the browser itself has no network permission and cannot execute page scripts.
"""
from __future__ import annotations
import hashlib
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler

SOURCES={"iana":"https://www.iana.org/domains/reserved",
         "rfc6455":"https://www.rfc-editor.org/rfc/rfc6455.html"}
MAX_HTML=1_048_576
MAX_TEXT=12000
MAX_LINKS=40
MAX_DETAILS=20


def source_url(source):
    if type(source) is not str or source not in SOURCES:
        raise ValueError("Unsupported public browser source")
    return SOURCES[source]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None


def _fetch(url):
    if url not in SOURCES.values():
        raise ValueError("Source not allowed")
    request=Request(url,headers={"User-Agent":"CANO-public-reader/1","Accept":"text/html"})
    with build_opener(_NoRedirect()).open(request,timeout=15) as response:
        if response.geturl()!=url or response.headers.get_content_type()!="text/html":
            raise ValueError("Unexpected source response")
        if response.headers.get("Content-Encoding","identity").lower()!="identity":
            raise ValueError("Unsupported encoded body")
        declared=response.headers.get("Content-Length")
        if declared is not None and not 1<=int(declared)<=MAX_HTML:
            raise ValueError("Source body exceeds bounds")
        raw=response.read(MAX_HTML+1)
        if not 1<=len(raw)<=MAX_HTML or (declared is not None and len(raw)!=int(declared)):
            raise ValueError("Invalid bounded source body")
        return raw


def _render(raw, *, expand_details=False):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,chromium_sandbox=True,timeout=20000)
        try:
            context=browser.new_context(java_script_enabled=False,offline=True,
                service_workers="block",accept_downloads=False)
            counts={"attempts":0,"responses":0,"finished":0,"blocked":0}
            def count_http(key,url):
                if url.lower().startswith(("http://","https://")):
                    counts[key]+=1
            context.on("request",lambda request:count_http("attempts",request.url))
            context.on("response",lambda response:count_http("responses",response.url))
            context.on("requestfinished",lambda request:count_http("finished",request.url))
            def deny(route):
                count_http("blocked",route.request.url)
                route.abort()
            context.route("**/*",deny)
            page=context.new_page()
            page.set_default_timeout(5000)
            # CSP is defense in depth; offline context and request denial
            # independently prevent network access, including subresources.
            html=('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                  'style-src \'unsafe-inline\'; form-action \'none\'; base-uri \'none\'">')
            page.set_content(html+raw.decode("utf-8",errors="replace"),wait_until="domcontentloaded",timeout=10000)
            counts["details_opened"]=0
            if expand_details:
                # Only native local disclosure state; no page script, click,
                # navigation, form submission or user-supplied selector.
                counts["details_opened"]=page.locator("details:not([open])").evaluate_all(
                    "(nodes, cap) => { const chosen = nodes.slice(0, cap); "
                    "for (const node of chosen) node.open = true; return chosen.length; }", MAX_DETAILS)
            title=page.title()[:300]
            body=page.locator("body").inner_text(timeout=5000)[:MAX_TEXT]
            hrefs=page.locator("a[href]").evaluate_all("(nodes) => nodes.slice(0,200).map(n => n.getAttribute('href'))")
            context.close()
            if counts["responses"] or counts["finished"]:
                raise ValueError("Browser isolation HTTP event detected")
            return title,body,hrefs,counts
        finally:
            browser.close()


def _safe_link(base,href):
    if type(href) is not str or not 1<=len(href)<=2048 or any(c.isspace() or ord(c)<32 or ord(c)==127 for c in href):
        return None
    try:
        url=urljoin(base,href)
        parsed=urlsplit(url)
        if (parsed.scheme not in ("http","https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return None
        _=parsed.port
        return url if len(url)<=2048 else None
    except ValueError:
        return None


def read_public_page(source, *, expand_details=False):
    if type(expand_details) is not bool:
        raise ValueError("Invalid disclosure option")
    url=source_url(source)
    raw=_fetch(url)
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_HTML:
        raise ValueError("Invalid bounded HTML")
    title,body,hrefs,counts=_render(raw,expand_details=expand_details)
    links=[]
    for href in hrefs:
        link=_safe_link(url,href)
        if link is not None and link not in links:
            links.append(link)
        if len(links)>=MAX_LINKS:
            break
    return {"source":source,"url":url,"title":title,"text":body,"links":links,
            "html_sha256":hashlib.sha256(raw).hexdigest(),"html_bytes":len(raw),
            "details_opened":counts["details_opened"],
            # Counts describe observed Chromium HTTP(S) context events,
            # not the separate bounded source fetch or OS-level traffic.
            "browser_network_requests":counts["finished"],
            "browser_http_attempts":counts["attempts"],
            "browser_http_responses":counts["responses"],
            "blocked_browser_requests":counts["blocked"],
            "browser_network_measurement":"chromium_context_events",
            "claim_verified":False,"execution_authorized":False}
