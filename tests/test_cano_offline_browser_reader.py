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
        with patch.object(m,"_fetch") as fetch:
            with self.assertRaises(ValueError):
                m.read_public_page("iana",expand_details=1)
            fetch.assert_not_called()



@unittest.skipUnless(importlib.util.find_spec("streamlit"),"Streamlit required for workspace UI")
class BrowserOwnerPanelTests(unittest.TestCase):
    def test_explicit_owner_request_and_scope(self):
        import json
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from streamlit.testing.v1 import AppTest
        from core.agent_colony import AgentColony
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"fixture.sqlite"
            c=AgentColony(db); agent=c.create_founder("Fixture","isolated")
            before=db.read_bytes()
            owner="oidc_"+"a"*64
            source=("import streamlit as st\n"
                    "from core.agent_colony import AgentColony\n"
                    "from core.cano_offline_workspace import render_offline_workspace\n"
                    f"c=AgentColony({str(db)!r})\n"
                    f"render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get('owner',{owner!r}))\n")
            label="Salt okunur tarayıcı"
            with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"required","CANO_BROWSER_READER_ENABLED":"1",
                                       "CANO_BROWSER_ISOLATED_RUNTIME":"1"}), \
                 patch("core.cano_browser_reader.read_public_page",return_value={"title":"Fixture","execution_authorized":False}) as read, \
                 patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app=AppTest.from_string(source).run()
                self.assertIn(label,app.selectbox[0].options)
                app.selectbox[0].select(label).run()
                read.assert_not_called()
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error)
                self.assertEqual(json.loads(app.json[0].value)["title"],"Fixture")
                read.assert_called_once_with("iana")
                app.session_state["owner"]="oidc_"+"b"*64
                app.run()
                self.assertFalse(app.json)
                app.session_state["owner"]="anonymous"
                app.run()
                self.assertNotIn(label,app.selectbox[0].options)
                app.session_state["owner"]=owner
                with patch.dict(os.environ,{"CANO_BROWSER_ISOLATED_RUNTIME":"0"}):
                    app.run()
                    self.assertNotIn(label,app.selectbox[0].options)
                self.assertEqual(read.call_count,1)
                provider.assert_not_called()
            self.assertEqual(db.read_bytes(),before)

if __name__=="__main__":
    unittest.main()
