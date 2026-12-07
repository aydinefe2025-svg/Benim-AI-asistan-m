import unittest
from unittest.mock import patch

from core.web_search import DuckDuckGoSearch, SearchError


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, size=-1):
        return self.body if size<0 else self.body[:size]


class WebSearchTests(unittest.TestCase):
    def test_parses_result_title_url_snippet(self):
        html = b"""
        <div class="result results_links">
          <div class="result__body">
            <h2><a class="result__a" href="https://example.org/paper">Example Paper</a></h2>
            <a class="result__snippet">A <b>useful</b> search snippet.</a>
          </div>
        </div>
        """
        with patch("core.web_search.urlopen", return_value=FakeResponse(html)):
            results = DuckDuckGoSearch().search("test topic")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Example Paper")
        self.assertEqual(results[0].url, "https://example.org/paper")
        self.assertEqual(results[0].snippet, "A useful search snippet.")
        self.assertEqual(results[0].publisher, "example.org")

    def test_empty_query_rejected(self):
        with self.assertRaises(ValueError):
            DuckDuckGoSearch().search("  ")

    def test_no_results_is_not_silently_claimed_as_success(self):
        with patch("core.web_search.urlopen", return_value=FakeResponse(b"<html>blocked</html>")):
            with self.assertRaises(SearchError):
                DuckDuckGoSearch().search("some query")


class SearchBoundaryTests(unittest.TestCase):
    def test_oversized_public_search_response_rejected(self):
        payload=b'<div class="result"><a class="result__a" href="https://example.org/paper">Paper</a></div>'+b'x'*1048577
        with patch("core.web_search.urlopen",return_value=FakeResponse(payload)):
            with self.assertRaises(SearchError):
                DuckDuckGoSearch().search("public topic")

    def test_malformed_and_deceptive_urls_do_not_poison_valid_results(self):
        from urllib.parse import quote
        target="https://example.org/paper?q=a%26b"
        wrapper="https://duckduckgo.com/l/?uddg="+quote(target,safe="")
        lookalike="https://notduckduckgo.com/l/?uddg="+quote("https://example.org/other",safe="")
        def row(url,title):
            return '<div class="result"><a class="result__a" href="'+url+'">'+title+'</a></div>'
        payload=(row("https://[invalid","Malformed")+
                 row("https://user:password@example.org/private","Credentials")+
                 row("https://example.org:99999/bad","Invalid port")+
                 row(lookalike,"Untrusted wrapper")+
                 row(wrapper,"Valid wrapped link")+
                 row("https://example.org/ordinary","Ordinary")).encode()
        with patch("core.web_search.urlopen",return_value=FakeResponse(payload)):
            results=DuckDuckGoSearch().search("public topic",max_results=10)
        self.assertEqual([r.url for r in results],[lookalike,target,"https://example.org/ordinary"])

if __name__ == "__main__":
    unittest.main()
