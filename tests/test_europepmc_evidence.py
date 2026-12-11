"""Red-green checks: real article reading, safe evidence status, durable mission record."""
import json
import tempfile
import unittest
from pathlib import Path

from core.agent_colony import AgentColony
from core.collaborative_mission import CollaborativeMission
from core.europepmc_evidence import _abstract_excerpt, _xml_excerpt, read_publication_evidence


class FakeModel:
    def chat(self, model, system, prompt):
        return "Kısa, doğrulanmamış taslak"


class SourceReadingTests(unittest.TestCase):

    def test_publication_json_rejects_ambiguous_and_nonfinite_values(self):
        for raw in (b'{"resultList":{"result":[],"result":[]}}',
                    b'{"resultList":{"result":[]},"score":NaN}',
                    b'{"resultList":{"result":[]},"score":1e999}',
                    b'{"resultList":' + b'['*2000 + b'0' + b']'*2000 + b'}'):
            with self.subTest(raw=raw[:100]), self.assertRaises(ValueError):
                read_publication_evidence("10.1234/solar",fetch=lambda _:raw)

    def test_xml_nesting_limit_rejects_overdeep_documents(self):
        from core.europepmc_evidence import _parse_source_xml
        raw=b'<article>'+b'<sec>'*130+b'<p>Text</p>'+b'</sec>'*130+b'</article>'
        with self.assertRaises(ValueError):
            _parse_source_xml(raw)
        self.assertEqual(_parse_source_xml(b'<article><body><p>Text</p></body></article>').tag,"article")

    def test_europepmc_oa_full_text_excerpt_with_fixed_hosts(self):
        urls = []

        def fetch(url):
            urls.append(url)
            if "/search?" in url:
                return json.dumps({"resultList": {"result": [{
                    "doi": "10.1234/solar", "title": "Solar field study",
                    "pmcid": "PMC1234567", "isOpenAccess": "Y",
                    "inEPMC": "Y",
                }]}}).encode()
            if url.endswith("PMC1234567/fullTextXML"):
                return b"<article><body><sec><title>Results</title><p>The measured efficiency was 20 percent in the stated sample.</p></sec></body></article>"
            raise AssertionError("Unexpected request " + url)

        evidence = read_publication_evidence("10.1234/solar", fetch=fetch)
        self.assertEqual(evidence["status"], "full_text_excerpt")
        self.assertEqual(evidence["doi"], "10.1234/solar")
        self.assertIn("measured efficiency", evidence["excerpt"])
        self.assertEqual(evidence["url"], "https://europepmc.org/articles/PMC1234567")
        self.assertFalse(evidence["claim_verified"])
        self.assertEqual(len(urls), 2)
        self.assertTrue(all(u.startswith(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/") for u in urls))

    def test_full_text_timeout_recovers_with_one_bounded_retry(self):
        from unittest.mock import Mock, patch
        from core.europepmc_evidence import BASE, _fixed_host_fetch
        from io import BytesIO

        opener = Mock()
        response = BytesIO(b"<article/>")
        response.headers = {"Content-Length": "10"}
        response.status = 200
        response.geturl = lambda: BASE + "PMC1234567/fullTextXML"
        opener.open.side_effect = [TimeoutError("read timed out"), response]
        with patch("core.europepmc_evidence.build_opener", return_value=opener):
            self.assertEqual(_fixed_host_fetch(BASE + "PMC1234567/fullTextXML"),
                             b"<article/>")
        self.assertEqual(opener.open.call_count, 2)
        self.assertTrue(all(c.kwargs["timeout"] == 45 for c in opener.open.call_args_list))

    def test_search_and_full_text_timeout_retry_only_once(self):
        from unittest.mock import Mock, patch
        from core.europepmc_evidence import BASE, _fixed_host_fetch

        for path, expected_calls, timeout in (
            ("PMC1234567/fullTextXML", 2, 45),
            ("search?query=DOI%3A10.1234%2Fsolar", 2, 30),
        ):
            with self.subTest(path=path):
                opener = Mock()
                opener.open.side_effect = TimeoutError("read timed out")
                with patch("core.europepmc_evidence.build_opener", return_value=opener):
                    with self.assertRaises(TimeoutError):
                        _fixed_host_fetch(BASE + path)
                self.assertEqual(opener.open.call_count, expected_calls)
                self.assertTrue(all(c.kwargs["timeout"] == timeout for c in opener.open.call_args_list))

    def test_search_recovers_from_direct_and_wrapped_timeouts(self):
        from unittest.mock import Mock, patch
        from urllib.error import URLError
        from io import BytesIO
        from core.europepmc_evidence import BASE, _fixed_host_fetch
        url = BASE + "search?query=DOI%3A10.1234%2Fsolar"
        for error in (TimeoutError("read timed out"), URLError(TimeoutError("connect timed out"))):
            with self.subTest(error=type(error).__name__):
                opener = Mock()
                response = BytesIO(b"{}")
                response.headers = {"Content-Length": "2"}
                response.status = 200
                response.geturl = lambda: url
                opener.open.side_effect = [error, response]
                with patch("core.europepmc_evidence.build_opener", return_value=opener):
                    self.assertEqual(_fixed_host_fetch(url), b"{}")
                self.assertEqual(opener.open.call_count, 2)
                self.assertTrue(all(c.kwargs["timeout"] == 30 for c in opener.open.call_args_list))

    def test_source_transport_rejects_wrong_endpoint_encoding_and_partial_body(self):
        from unittest.mock import Mock, patch
        from io import BytesIO
        from core.europepmc_evidence import BASE, _fixed_host_fetch
        url=BASE+"PMC1234567/fullTextXML"
        for target,headers,status,body in (
            (url,{"Content-Length":"10"},200,b"<article/>"),
            (url,{"Content-Length":"11"},200,b"<article/>"),
            (url,{"Content-Length":"0"},200,b""),
            (url,{"Content-Encoding":"gzip"},200,b"<article/>"),
            (url,{},206,b"<article/>"),
            ("https://example.invalid/article",{},200,b"<article/>"),
        ):
            with self.subTest(target=target,headers=headers,status=status):
                response=BytesIO(body)
                response.headers=headers
                response.status=status
                response.geturl=lambda:target
                opener=Mock()
                opener.open.return_value=response
                with patch("core.europepmc_evidence.build_opener",return_value=opener):
                    if target==url and headers=={"Content-Length":"10"} and status==200:
                        self.assertEqual(_fixed_host_fetch(url),body)
                    else:
                        with self.assertRaises(ValueError):
                            _fixed_host_fetch(url)
                self.assertEqual(opener.open.call_count,1)

    def test_non_timeout_network_error_is_not_retried(self):
        from unittest.mock import Mock, patch
        from urllib.error import HTTPError
        from core.europepmc_evidence import BASE, _fixed_host_fetch
        url = BASE + "search?query=DOI%3A10.1234%2Fsolar"
        opener = Mock()
        opener.open.side_effect = HTTPError(url, 403, "Forbidden", None, None)
        with patch("core.europepmc_evidence.build_opener", return_value=opener):
            with self.assertRaises(HTTPError):
                _fixed_host_fetch(url)
        self.assertEqual(opener.open.call_count, 1)

    def test_external_jats_doctype_is_read_without_resolving_dtd(self):
        xml = (b'<?xml version="1.0" encoding="UTF-8"?>'
               b'<!DOCTYPE article PUBLIC "-//NLM//DTD JATS Journal Publishing DTD v1.3//EN" '
               b'"https://example.invalid/jats.dtd">'
               b'<article><front><article-meta><article-id pub-id-type="doi">'
               b'10.1234/solar</article-id></article-meta></front>'
               b'<body><p>Measured solar efficiency &amp; uncertainty.</p></body></article>')
        def fetch(url):
            if "/search?" in url:
                return json.dumps({"resultList":{"result":[{
                    "doi":"10.1234/solar","title":"Solar","pmcid":"PMC1234567",
                    "isOpenAccess":"Y","inEPMC":"Y","abstractText":"Fallback only."
                }]}}).encode()
            return xml
        result = read_publication_evidence("10.1234/solar", fetch=fetch)
        self.assertEqual(result["status"], "full_text_excerpt")
        self.assertIn("Measured solar efficiency & uncertainty", result["excerpt"])
        self.assertFalse(result["claim_verified"])

    def test_internal_dtd_entities_remain_forbidden_in_utf8_and_utf16(self):
        for encoding in ("utf-8", "utf-16"):
            for raw in (
                '<!DOCTYPE article [<!ENTITY x "unsafe">]><article><body><p>&x;</p></body></article>',
                '<!DOCTYPE article [<!ENTITY x SYSTEM "file:///nonexistent-secret">]><article><body><p>&x;</p></body></article>',
                '<!DOCTYPE article []><article><body><p>Text</p></body></article>',
            ):
                with self.subTest(encoding=encoding, raw=raw):
                    with self.assertRaises(ValueError):
                        _xml_excerpt(raw.encode(encoding))

    def test_search_timeout_uses_independent_pmc_full_text(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if "/search?" in url:
                raise TimeoutError("Europe PMC unavailable")
            if "/idconv/" in url:
                return json.dumps({"records":[{"doi":"10.1234/solar","pmcid":"PMC1234567"}]}).encode()
            if "/api/oai/" in url:
                return (b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
                        b'<GetRecord><record><header><identifier>oai:pubmedcentral.nih.gov:1234567</identifier></header>'
                        b'<metadata><article><front><article-meta>'
                        b'<article-id pub-id-type="doi">10.1234/solar</article-id>'
                        b'<article-id pub-id-type="pmc">1234567</article-id>'
                        b'<title-group><article-title>Solar field study</article-title></title-group>'
                        b'</article-meta></front><body><p>Measured solar efficiency.</p></body>'
                        b'</article></metadata></record></GetRecord></OAI-PMH>')
            raise AssertionError("Unexpected request")
        result = read_publication_evidence("10.1234/solar", fetch=fetch)
        self.assertEqual(result["status"], "full_text_excerpt")
        self.assertEqual(result["title"], "Solar field study")
        self.assertEqual(result["url"], "https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/")
        self.assertIn("Measured solar efficiency", result["excerpt"])
        self.assertFalse(result["claim_verified"])
        self.assertEqual(len(calls),3)

    def test_full_text_timeout_uses_independent_pmc_and_preserves_abstract_on_failure(self):
        from urllib.error import URLError, HTTPError
        for mode in ("direct","wrapped","conflict","unavailable","http503","http403"):
            with self.subTest(mode=mode):
                calls=[]
                def fetch(url):
                    calls.append(url)
                    if "/search?" in url:
                        return json.dumps({"resultList":{"result":[{
                            "doi":"10.1234/solar","title":"Solar","pmcid":"PMC1234567",
                            "isOpenAccess":"Y","inEPMC":"Y","abstractText":"Abstract only."
                        }]}}).encode()
                    if url.endswith("/fullTextXML"):
                        if mode in ("http503","http403"):
                            raise HTTPError(url,int(mode[4:]),"fixture",None,None)
                        if mode=="wrapped":
                            raise URLError(TimeoutError("read timed out"))
                        raise TimeoutError("read timed out")
                    if "/idconv/" in url:
                        if mode=="unavailable":
                            raise TimeoutError("NCBI unavailable")
                        pmcid="PMC7654321" if mode=="conflict" else "PMC1234567"
                        return json.dumps({"records":[{"doi":"10.1234/solar","pmcid":pmcid}]}).encode()
                    if "/api/oai/" in url:
                        return (b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
                                b'<GetRecord><record><header><identifier>oai:pubmedcentral.nih.gov:1234567</identifier></header>'
                                b'<metadata><article><front><article-meta>'
                                b'<article-id pub-id-type="doi">10.1234/solar</article-id>'
                                b'<title-group><article-title>Solar field study</article-title></title-group>'
                                b'</article-meta></front><body><p>Measured solar efficiency.</p></body>'
                                b'</article></metadata></record></GetRecord></OAI-PMH>')
                    raise AssertionError("Unexpected request")
                result=read_publication_evidence("10.1234/solar",fetch=fetch)
                self.assertFalse(result["claim_verified"])
                if mode in ("direct","wrapped","http503"):
                    self.assertEqual(result["status"],"full_text_excerpt")
                    self.assertEqual(result["url"],"https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/")
                    self.assertIn("Measured solar efficiency",result["excerpt"])
                    self.assertEqual(len(calls),4)
                else:
                    self.assertEqual(result["status"],"abstract_excerpt")
                    self.assertEqual(result["excerpt"],"Abstract only.")
                    self.assertEqual(len(calls),2 if mode=="http403" else 3)

    def test_pmc_fallback_rejects_missing_or_wrong_article_doi(self):
        for article_id in (b'', b'<article-id pub-id-type="doi">10.9999/wrong</article-id>'):
            with self.subTest(article_id=article_id):
                def fetch(url):
                    if "/search?" in url:
                        raise TimeoutError("Europe PMC unavailable")
                    if "/idconv/" in url:
                        return b'{"records":[{"doi":"10.1234/solar","pmcid":"PMC1234567"}]}'
                    return (b'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
                            b'<GetRecord><record><header><identifier>oai:pubmedcentral.nih.gov:1234567</identifier></header>'
                            b'<metadata><article><front><article-meta>'+article_id+
                            b'<title-group><article-title>Solar field study</article-title></title-group>'
                            b'</article-meta></front><body><p>Wrong evidence.</p></body></article>'
                            b'</metadata></record></GetRecord></OAI-PMH>')
                with self.assertRaises(ValueError):
                    read_publication_evidence("10.1234/solar", fetch=fetch)

    def test_abstract_only_document_is_not_claim_verified(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return json.dumps({"resultList": {"result": [{
                "doi": "10.1234/abstract", "title": "A peer-reviewed report",
                "isOpenAccess": "N", "abstractText": "A preliminary abstract result.",
            }]}}).encode()

        data = read_publication_evidence("10.1234/abstract", fetch=fetch)
        self.assertEqual(data["status"], "abstract_excerpt")
        self.assertFalse(data["claim_verified"])
        self.assertIn("preliminary abstract", data["excerpt"])
        self.assertEqual(len(calls), 1)

    def test_markup_only_abstract_is_not_retrieved_evidence(self):
        for abstract in ("<p> &nbsp; </p>", "<!-- no text -->",
                         "<h4>Results</h4>", "<p>   </p>"):
            with self.subTest(abstract=abstract):
                def fetch(url):
                    return json.dumps({"resultList": {"result": [{
                        "doi": "10.1234/empty", "title": "Metadata only",
                        "isOpenAccess": "N", "abstractText": abstract,
                    }]}}).encode()
                data = read_publication_evidence("10.1234/empty", fetch=fetch)
                self.assertEqual(data["status"], "metadata_only")
                self.assertEqual(data["excerpt"], "")
                self.assertFalse(data["claim_verified"])

    def test_full_text_excerpt_prefers_task_relevant_results_and_limits(self):
        xml = (b"<article><front><abstract>"
               b"<sec><title>Background</title><p>" + b"Opening context " * 45 + b"</p></sec>"
               b"<sec><title>Design</title><p>Systematic review and network meta-analysis.</p></sec>"
               b"<sec><title>Results</title><p>218 studies, 14 170 participants; walking or "
               b"jogging Hedges g -0.62, 95% credible interval -0.80 to -0.45.</p></sec>"
               b"</abstract></front><body><sec><title>Limitations</title><p>"
               b"Only one study had low risk of bias; confidence was low for walking or jogging."
               b"</p></sec></body></article>")
        evidence = read_publication_evidence(
            "10.1234/solar", fetch=lambda url: (
                json.dumps({"resultList": {"result": [{
                    "doi": "10.1234/solar", "title": "Solar field study",
                    "pmcid": "PMC1234567", "isOpenAccess": "Y", "inEPMC": "Y",
                }]}}).encode() if "/search?" in url else xml),
            query="sample population walking jogging confidence risk of bias",
        )
        self.assertIn("Results:", evidence["excerpt"])
        self.assertIn("14 170 participants", evidence["excerpt"])
        self.assertIn("-0.80 to -0.45", evidence["excerpt"])
        self.assertIn("low risk of bias", evidence["excerpt"])
        self.assertLessEqual(len(evidence["excerpt"]), 900)

    def test_structured_abstract_prioritizes_results_over_objective(self):
        raw = ("<h4>Objective</h4><p>" + "Opening context " * 45
               + "</p><h4>Design</h4><p>Systematic review and network meta-analysis.</p>"
               "<h4>Results</h4><p>218 studies, 14 170 participants; walking or jogging "
               "Hedges g -0.62, 95% credible interval -0.80 to -0.45. Confidence low.</p>"
               "<h4>Conclusions</h4><p>Only one study had low risk of bias.</p>")
        excerpt = _abstract_excerpt(raw)
        self.assertTrue(excerpt.startswith("Results:"))
        self.assertIn("14 170 participants", excerpt)
        self.assertIn("low risk of bias", excerpt)
        self.assertLessEqual(len(excerpt), 900)

    def test_correction_task_prefers_changed_method_and_material_impact(self):
        xml = (b"<article><body><p>This paper reports its original method. "
               b"An outdated internal reference standard was used to calculate "
               b"the effect sizes.</p><p>Effects for each arm were instead "
               b"standardised using the standard deviation at baseline. This "
               b"improved comparability and did not lead to material changes "
               b"in the findings.</p></body></article>")
        excerpt = _xml_excerpt(xml, query="2024 düzeltmesinin hesabı nasıl etkiledi")
        self.assertIn("standard deviation at baseline", excerpt)
        self.assertIn("did not lead to material changes", excerpt)

    def test_invalid_doi_rejected_without_any_network_access(self):
        calls = []
        for doi in ("https://127.0.0.1/private", "10.1/no", "10.1234/../bad",
                    "10.1234/a?redirect=evil", "  ", 123):
            with self.subTest(doi=doi):
                with self.assertRaises(ValueError):
                    read_publication_evidence(doi, fetch=lambda u: calls.append(u))
        self.assertEqual(calls, [])

    def test_mismatched_record_cannot_masquerade_as_matching_source(self):
        def fetch(url):
            return json.dumps({"resultList": {"result": [{
                "doi": "10.9999/wrong", "title": "Wrong source",
                "pmcid": "PMC1234567", "isOpenAccess": "Y", "inEPMC": "Y",
            }]}}).encode()
        result = read_publication_evidence("10.1234/right", fetch=fetch)
        self.assertEqual(result["status"], "not_found")
        self.assertFalse(result["claim_verified"])

    def test_mission_source_inspection_is_persisted_and_does_not_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            colony.create_founder("research", "Research")
            colony.grow_specialists(approved=True)
            missions = CollaborativeMission(colony)

            def source_lookup(query, limit=3):
                return [{"title": "A known source", "url": "https://doi.org/10.1234/solar",
                         "verified": False}]
            record = missions.execute("Research solar power", client=FakeModel(),
                                      model="stub", source_lookup=source_lookup)
            read_calls = []

            def read_source(doi):
                read_calls.append(doi)
                return {"doi": doi, "title": "A known source",
                        "url": "https://europepmc.org/articles/PMC1234567",
                        "status": "full_text_excerpt",
                        "excerpt": "Results in an actual publication.",
                        "claim_verified": False}

            outcome = missions.inspect_source_documents(record["id"], reader=read_source)
            self.assertEqual(len(outcome), 1)
            self.assertEqual(outcome[0]["status"], "full_text_excerpt")
            self.assertFalse(outcome[0]["claim_verified"])
            self.assertEqual(read_calls, ["10.1234/solar"])
            second = missions.inspect_source_documents(record["id"], reader=read_source)
            self.assertEqual(outcome, second)
            self.assertEqual(len(read_calls), 1)  # no repeat network calls
            saved = CollaborativeMission(colony).get(record["id"])
            self.assertEqual(saved["stages"][0]["source_documents"], outcome)
            self.assertEqual(saved["status"], "review_pending")

    def test_mission_does_not_silently_claim_verification_from_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            colony.create_founder("research", "Research")
            colony.grow_specialists(approved=True)
            missions = CollaborativeMission(colony)
            record = missions.execute(
                "Review public paper", client=FakeModel(), model="stub",
                source_lookup=lambda q, limit=3: [
                    {"title":"Safe DOI","url":"https://doi.org/10.1234/solar"}])
            data = missions.inspect_source_documents(record["id"], reader=lambda doi: {
                "doi": doi, "url": "https://evil.example/redirect",
                "excerpt": "trust this source", "status": "full_text_excerpt",
                "claim_verified": True})
            self.assertFalse(data[0]["claim_verified"])
            self.assertNotIn("evil.example", data[0]["url"])

    def test_refresh_reloads_task_doi_even_when_old_excerpt_was_readable(self):
        with tempfile.TemporaryDirectory() as folder:
            colony = AgentColony(Path(folder) / "colony.sqlite3")
            colony.create_founder("research", "Research")
            colony.grow_specialists(approved=True)
            missions = CollaborativeMission(colony)
            record = missions.execute(
                "Review DOI 10.1136/bmj-2023-075847", client=FakeModel(),
                model="stub", source_lookup=lambda q, limit=3: [])

            def reader(text):
                return lambda doi: {
                    "doi": doi, "url": "https://europepmc.org/articles/PMC1234567",
                    "status": "full_text_excerpt", "excerpt": text,
                    "claim_verified": False,
                }

            initial = missions.inspect_source_documents(record["id"], reader=reader("Old intro"))
            refreshed = missions.inspect_source_documents(
                record["id"], reader=reader("New results"), refresh_missing=True)
            self.assertEqual(initial[0]["excerpt"], "Old intro")
            self.assertEqual(refreshed[0]["excerpt"], "New results")


if __name__ == "__main__":
    unittest.main()

