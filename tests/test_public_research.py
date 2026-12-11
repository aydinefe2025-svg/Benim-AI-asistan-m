import unittest
from urllib.parse import parse_qs, urlsplit
from core.public_research import research_sources


class ResearchTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(research_sources("  ", fetch=lambda url: {}), [])

    def test_sources(self):
        def mock(url):
            assert "gsrsearch=stellar+evolution" in url
            return {"query": {"pages": {
                "1": {"title": "Star", "fullurl": "https://en.wikipedia.org/wiki/Star"},
                "2": {"title": "Bad", "fullurl": "http://evil.invalid/"}
            }}}
        self.assertEqual(research_sources("stellar evolution", fetch=mock),
                         [{"title": "Star", "url": "https://en.wikipedia.org/wiki/Star"}])

    def test_limit(self):
        def mock(url):
            assert "gsrlimit=5" in url
            return {}
        self.assertEqual(research_sources("x", limit=999, fetch=mock), [])


    def test_turkish_research_instructions_reduce_to_topic(self):
        def mock(url):
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query["gsrsearch"], ["kütleçekimsel merceklenme"])
            return {"query": {"pages": {
                "1": {"title": "Kütleçekimsel merceklenme",
                      "fullurl": "https://tr.wikipedia.org/wiki/K%C3%BCtle%C3%A7ekimsel_merceklenme"}
            }}}
        results = research_sources(
            "Araştır kütleçekimsel merceklenme; kaynaklarını numaralı bağlantı olarak listele.",
            fetch=mock,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Kütleçekimsel merceklenme")

    def test_turkish_evidence_request_keeps_only_subject_terms(self):
        def mock(url):
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query["gsrsearch"], ["kütleçekimsel merceklenme"])
            return {}
        research_sources(
            "Araştır kütleçekimsel merceklenme. Yalnızca doğrulanmış kaynak pasajlarından "
            "numaralı bağlantı ver; pasaj alınamazsa bunu açıkça belirt.",
            fetch=mock,
        )


    def test_public_metadata_rejects_oversized_body_and_skips_malformed_rows(self):
        from unittest.mock import patch
        from io import BytesIO
        class Response(BytesIO):
            headers={}
            def geturl(self):
                return self.url
        raw=b'{"query":{"pages":{}}}'+b' '*1000001
        response=Response(raw)
        with patch("core.public_research.urlopen",return_value=response) as opened:
            with self.assertRaises(ValueError):
                research_sources("stellar evolution")
        pages={"1":None,"2":{"title":"Malformed rank","index":"bad","fullurl":"https://en.wikipedia.org/wiki/Bad"},
               "3":{"title":"Star","index":1,"fullurl":"https://en.wikipedia.org/wiki/Star"},
               "4":{"title":"Invalid URL","index":2,"fullurl":"https://en.wikipedia.org/wiki/Star?redirect=1"}}
        self.assertEqual(research_sources("stellar evolution",fetch=lambda _:{"query":{"pages":pages}}),
                         [{"title":"Star","url":"https://en.wikipedia.org/wiki/Star"}])



class ResearchJSONBoundaryTests(unittest.TestCase):
    def read(self, payload):
        from io import BytesIO
        from core.research_http import read_json
        class Response(BytesIO):
            headers = {}
            def geturl(self):
                return 'https://api.crossref.org/works?rows=1'
        return read_json('https://api.crossref.org/works?rows=1', max_bytes=10000,
                         timeout=1, user_agent='test',
                         open_request=lambda request, timeout: Response(payload))

    def test_rejects_ambiguous_and_nonfinite_json(self):
        for payload in (b'{"message":{"items":[],"items":[1]}}', b'{"score":NaN}',
                        b'{"score":Infinity}', b'{"score":1e999}'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.read(payload)

    def test_deep_malformed_json_is_controlled_error(self):
        with self.assertRaises(ValueError):
            self.read(b'[' * 2000 + b'0' + b']' * 2000)

    def test_normal_json_preserved(self):
        self.assertEqual(self.read(b'{"message":{"items":[{"score":1.25}]}}'),
                         {"message":{"items":[{"score":1.25}]}})

if __name__ == "__main__":
    unittest.main()
