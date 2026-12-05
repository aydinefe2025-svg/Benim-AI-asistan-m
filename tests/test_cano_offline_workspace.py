"""Exercise all verified tools from the same real Streamlit widget session."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace

class OfflineWorkspaceTest(unittest.TestCase):
    def test_missing_owner_does_not_render_or_touch_data(self):
        render_offline_workspace(object(),None,None,owner_key=None)

    @unittest.skipUnless(find_spec("streamlit"), "Streamlit not installed")
    def test_five_tools_without_provider_from_one_panel(self):
        from streamlit.testing.v1 import AppTest
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private-copy.sqlite3"
            c=AgentColony(path);a=c.create_founder("Fixture","isolated")
            c.feedback(a,"first","read the scale","evidence 1",accepted=True)
            c.feedback(a,"second","record the unit","evidence 2",accepted=True)
            c.feedback(a,"waiting","not available","evidence 3")
            before=path.read_bytes()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
def no_model(*args,**kwargs): raise AssertionError("provider called")
c.run=no_model
render_offline_workspace(st,c,{a!r},owner_key="fixture-owner" if st.session_state.get("signed_in",True) else None)
""").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.selectbox),1)
            self.assertEqual(len(app.selectbox[0].options),5)
            self.assertEqual(len(app.button),1)
            app.button[0].click().run()
            self.assertIn("0 model",app.success[0].value)
            app.selectbox[0].select("Öğrenme makbuzu").run()
            app.button[0].click().run()
            self.assertTrue(app.get("download_button"))
            app.selectbox[0].select("Onaylı ders bul").run()
            app.text_input[0].set_value("first")
            app.button[0].click().run()
            self.assertEqual(app.text[0].value,"read the scale")
            app.selectbox[0].select("Ölçüm hesabı").run()
            app.text_area[0].set_value("deger;birim\n1,5;mm\n2,5;mm")
            app.button[0].click().run()
            self.assertIn("Ortalama: 2 mm",app.success[0].value)
            app.selectbox[0].select("İki CSV'yi karşılaştır").run()
            for field in app.text_area: field.set_value("id,value,unit\nA,4,mm")
            app.button[0].click().run()
            self.assertIn("Tüm kayıtlar",app.success[0].value)
            app.selectbox[0].select("Ders kuyruğu").run()
            self.assertIn("0 model",app.success[0].value)
            self.assertEqual(before,path.read_bytes())
            app.session_state["signed_in"]=False
            app.run()
            self.assertFalse(app.exception)
            self.assertFalse(app.button)
            self.assertFalse(app.selectbox)
            self.assertFalse(app.success)
