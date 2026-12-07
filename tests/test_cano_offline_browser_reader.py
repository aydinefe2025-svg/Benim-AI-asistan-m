import importlib.util
import unittest
from unittest.mock import patch


class BrowserReaderTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_browser_reader"),
                             "Bounded browser reader missing")
        from core import cano_browser_reader
        return cano_browser_reader

    def test_source_selection_and_bounds(self):
        m=self.module()
        self.assertEqual(m.source_url("iana"),"https://www.iana.org/domains/reserved")
        for invalid in ("https://example.com/", "file:///etc/passwd", "iana?x=y",None):
            with self.subTest(value=invalid),self.assertRaises(ValueError):
                m.source_url(invalid)
        with patch.object(m,"_fetch",return_value=b"x"*(m.MAX_HTML+1)), \
             patch.object(m,"_render") as render:
            with self.assertRaises(ValueError):
                m.read_public_page("iana")
            render.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("playwright"),"Optional Chromium acceptance")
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
        self.assertFalse(result["claim_verified"])
        self.assertFalse(result["execution_authorized"])

if __name__=="__main__":
    unittest.main()
