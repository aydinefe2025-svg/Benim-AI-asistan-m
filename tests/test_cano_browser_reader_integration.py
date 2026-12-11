import importlib.util
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("playwright"),"Optional real Chromium integration")
class BrowserIntegrationTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_browser_reader"),"Browser reader missing")
        from core import cano_browser_reader
        return cano_browser_reader

    def test_actual_browser_is_inert_and_bounded(self):
        m=self.module()
        html=b"""<!doctype html><title>Fixture title</title>
        <script>document.title='executed';fetch('https://example.com/secret')</script>
        <img src='https://example.com/image.png'>
        <h1>Visible heading</h1><p>Useful public text.</p>
        <a href='/domains/example'>Relative link</a>
        <a href='javascript:alert(1)'>Unsafe</a>
        <a href='https://user:pw@example.com/'>Credentialed</a>
        <p style='display:none'>Hidden phrase</p>"""
        with patch.object(m,"_fetch",return_value=html) as fetch:
            result=m.read_public_page("iana")
        fetch.assert_called_once_with("https://www.iana.org/domains/reserved")
        self.assertEqual(result["title"],"Fixture title")
        self.assertIn("Useful public text",result["text"])
        self.assertNotIn("Hidden phrase",result["text"])
        self.assertEqual(result["links"],["https://www.iana.org/domains/example"])
        self.assertEqual(result["browser_network_requests"],0)
        self.assertEqual(result["browser_http_responses"],0)
        self.assertGreaterEqual(result["browser_http_attempts"],result["blocked_browser_requests"])
        self.assertEqual(result["browser_network_measurement"],"chromium_context_events")
        self.assertFalse(result["claim_verified"])
        self.assertFalse(result["execution_authorized"])


    def test_explicit_disclosure_expansion_stays_inert_and_bounded(self):
        m=self.module()
        html=(b"<title>Fixture</title><details><summary>First</summary>"
              b"<p>Expanded evidence marker</p><script>fetch('https://example.com')</script>"
              b"<form action='https://example.com'><input name='q'></form></details>"
              + b"".join(b"<details><summary>More</summary><p>Extra</p></details>" for _ in range(24)))
        with patch.object(m,"_fetch",return_value=html) as fetch:
            closed=m.read_public_page("iana")
            opened=m.read_public_page("iana",expand_details=True)
        self.assertNotIn("Expanded evidence marker",closed["text"])
        self.assertIn("Expanded evidence marker",opened["text"])
        self.assertEqual(opened["details_opened"],20)
        self.assertEqual(opened["browser_http_responses"],0)
        self.assertEqual(opened["browser_network_requests"],0)
        self.assertFalse(opened["execution_authorized"])
        self.assertEqual(fetch.call_count,2)


if __name__=="__main__":
    unittest.main()
