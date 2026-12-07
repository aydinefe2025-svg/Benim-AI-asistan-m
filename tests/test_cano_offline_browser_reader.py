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


if __name__=="__main__":
    unittest.main()
