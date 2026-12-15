"""Exercise the real owner colony panel, with a model unavailable and no hosted credentials."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core.agent_colony import AgentColony

@unittest.skipUnless(find_spec("streamlit"), "Streamlit not installed")
class OfflineParentPanelTest(unittest.TestCase):
    def test_all_five_tools_within_full_colony_panel_without_model(self):
        from streamlit.testing.v1 import AppTest
        session="b"*32
        with TemporaryDirectory() as t:
            source=Path(t)/f"colony.{session}.sqlite3"
            c=AgentColony(source)
            a=c.create_founder("Fixture agent","synthetic")
            c.feedback(a,"same task","Fixture lesson","evidence 1",accepted=True)
            c.feedback(a,"different task","Another lesson","evidence 2",accepted=True)
            c.feedback(a,"pending","Pending lesson","evidence 3",accepted=False)
            before=source.read_bytes()
            fixture=AppTest.from_string(f"""
import streamlit as st
from core.colony_panel import render_colony_panel
st.session_state['agent_task_session_id']={session!r}
render_colony_panel(st, answer=None,
    owner_key='fixture-owner' if st.session_state.get('signed_in',True) else None,
    database_url=None, local_benchmark_route=None)
""")
            def element(items,label):
                return next(x for x in items if x.label==label)
            def select(label):
                element(fixture.selectbox,"Modelsiz çalışma alanı").select(label).run()
                self.assertFalse(fixture.exception,fixture.exception)
            def click(label):
                element(fixture.button,label).click().run()
                self.assertFalse(fixture.exception,fixture.exception)
            def has_value(items,text):
                return any(text in x.value for x in items)
            with patch.dict("os.environ",{"AGENT_COLONY_DB_PATH":str(Path(t)/"colony.sqlite3")}), \
                 patch.object(AgentColony,"run",side_effect=AssertionError("model invoked")) as provider:
                fixture.run()
                self.assertFalse(fixture.exception,fixture.exception)
                click("Ders kuyruğunu modelsiz denetle")
                self.assertTrue(has_value(fixture.success,"0 model çağrısı"))
                select("Öğrenme makbuzu")
                click("Öğrenme hazırlığını modelsiz ölç")
                self.assertTrue(has_value(fixture.caption,"2/2 farklı kabul edilmiş kanıt"))
                select("Onaylı ders bul")
                element(fixture.text_input,"Daha önceki görev metni").set_value("same task")
                click("Onaylı dersi modelsiz bul")
                self.assertTrue(has_value(fixture.text,"Fixture lesson"))
                select("Ölçüm hesabı")
                element(fixture.text_area,"Veya CSV içeriğini yapıştır").set_value("deger;birim\n1,5;mm\n2,5;mm")
                click("Ölçümleri modelsiz hesapla")
                self.assertTrue(has_value(fixture.success,"Ortalama: 2 mm"))
                select("İki CSV'yi karşılaştır")
                for label in ("Veya birinci CSV'yi yapıştır","Veya ikinci CSV'yi yapıştır"):
                    element(fixture.text_area,label).set_value("id,value,unit\nA,4,mm")
                click("Ölçümleri modelsiz karşılaştır")
                self.assertTrue(has_value(fixture.success,"Tüm kayıtlar"))
                fixture.session_state["signed_in"]=False
                fixture.run()
                self.assertFalse(fixture.exception,fixture.exception)
                self.assertFalse(any(x.label=="Modelsiz çalışma alanı" for x in fixture.selectbox))
                self.assertFalse(has_value(fixture.success,"Tüm kayıtlar"))
                provider.assert_not_called()
            self.assertEqual(before,source.read_bytes())

    def test_normal_task_form_works_without_provider_and_rejects_unsupported_task(self):
        from streamlit.testing.v1 import AppTest
        session="c"*32
        with TemporaryDirectory() as t:
            source=Path(t)/f"colony.{session}.sqlite3"
            colony=AgentColony(source)
            colony.create_founder("Fixture agent","synthetic")
            before=source.read_bytes()
            fixture=AppTest.from_string(f"""
import streamlit as st
from core.colony_panel import render_colony_panel
st.session_state['agent_task_session_id']={session!r}
render_colony_panel(st, answer=None,
    owner_key='fixture-owner' if st.session_state.get('signed_in',True) else None,
    database_url=None, local_benchmark_route=None)
""")
            def submit(task):
                fields=[x for x in fixture.text_area if x.label=="Ajana verilecek görev"]
                self.assertEqual(len(fields),1)
                fields[0].set_value(task)
                next(x for x in fixture.button if x.label=="Uzmanı çalıştır").click().run()
                self.assertFalse(fixture.exception,fixture.exception)
            def success(text):
                return any(text in x.value for x in fixture.success)
            with patch.dict("os.environ",{"AGENT_COLONY_DB_PATH":str(Path(t)/"colony.sqlite3")}):
                fixture.run()
                self.assertFalse(fixture.exception,fixture.exception)
                submit("-48 ÷ 6 işleminin sonucunu yalnızca tam sayı olarak yaz.")
                self.assertTrue(success("Yerel sonuç: -8"))
                self.assertTrue(success("0 model çağrısı"))
                submit("7 / 2 işleminin sonucunu yalnızca tam sayı olarak yaz.")
                self.assertFalse(success("Yerel sonuç:"))
                self.assertTrue(any("desteklenmiyor" in x.value for x in fixture.warning))
                submit("12 × 13 işleminin sonucunu yalnızca tam sayı olarak yaz.")
                self.assertTrue(success("Yerel sonuç: 156"))
                fixture.session_state["signed_in"]=False
                fixture.run()
                self.assertFalse(fixture.exception,fixture.exception)
                self.assertFalse(any(x.label=="Uzmanı çalıştır" for x in fixture.button))
                self.assertFalse(success("Yerel sonuç:"))
            self.assertEqual(source.read_bytes(),before)

    def test_mentor_contribution_is_pending_with_provenance_and_no_model_call(self):
        from streamlit.testing.v1 import AppTest
        session = "d" * 32
        with TemporaryDirectory() as t:
            source = Path(t) / f"colony.{session}.sqlite3"
            colony = AgentColony(source)
            agent = colony.create_founder("Fixture agent", "synthetic")
            fixture = AppTest.from_string(f"""
import streamlit as st
from core.colony_panel import render_colony_panel
st.session_state['agent_task_session_id']={session!r}
render_colony_panel(st, answer=None, owner_key='fixture-owner',
    database_url=None, local_benchmark_route=None)
""")
            def field(items, label):
                return next(x for x in items if x.label == label)
            with patch.dict("os.environ", {"AGENT_COLONY_DB_PATH": str(Path(t) / "colony.sqlite3")}), \
                 patch.object(AgentColony, "run", side_effect=AssertionError("model invoked")) as model:
                fixture.run()
                self.assertFalse(fixture.exception, fixture.exception)
                field(fixture.selectbox, "Öğretmen kaynağı").select("Claude")
                field(fixture.text_input, "Öğretmen katkısının konusu").set_value("Matematik")
                field(fixture.text_area, "Öğretmenden öğrenilecek öneri").set_value("Sonucu bağımsız hesapla.")
                field(fixture.text_input, "Özgün yanıt veya deney referansı").set_value("fixture-evidence")
                field(fixture.button, "Öğretmen katkısını incelemeye al").click().run()
                self.assertFalse(fixture.exception, fixture.exception)
                model.assert_not_called()
            pending = colony.list_pending_feedback(agent)
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["lesson"], "Sonucu bağımsız hesapla.")
            self.assertEqual(pending[0]["evidence"], "mentor_import_v1:Claude; reference:fixture-evidence")
            self.assertEqual(colony.list_accepted_feedback(agent), [])

    def test_cell_overview_uses_current_records_without_model_or_writes(self):
        from streamlit.testing.v1 import AppTest
        session = "e" * 32
        with TemporaryDirectory() as t:
            source = Path(t) / f"colony.{session}.sqlite3"
            colony = AgentColony(source)
            root = colony.create_founder("Research <b>root</b>", "synthetic")
            child = colony.spawn(root, "Reviewer", "synthetic", approved=True)
            with colony._db() as db:
                db.execute("UPDATE colony_agents SET state='inactive' WHERE id=?", (child,))
            before = source.read_bytes()
            fixture = AppTest.from_string(f"""
import streamlit as st
from core.colony_panel import render_colony_panel
st.session_state['agent_task_session_id']={session!r}
slot = st.container()
render_colony_panel(st, answer=None,
    owner_key='fixture-owner' if st.session_state.get('signed_in',True) else None,
    database_url=None, local_benchmark_route=None, overview=slot)
""")
            def overview():
                return [x.value for x in fixture.markdown if 'cano-cell-overview' in x.value]
            with patch.dict("os.environ", {"AGENT_COLONY_DB_PATH": str(Path(t) / "colony.sqlite3")}), \
                 patch.object(AgentColony, "run", side_effect=AssertionError("model invoked")) as model:
                fixture.run()
                self.assertFalse(fixture.exception, fixture.exception)
                self.assertEqual(len(overview()), 1)
                panel = overview()[0]
                self.assertIn("1 etkin", panel)
                self.assertIn("1 pasif", panel)
                self.assertIn("Research &lt;b&gt;root&lt;/b&gt;", panel)
                self.assertNotIn("Research <b>root</b>", panel)
                self.assertIn("Reviewer", panel)
                self.assertIn(root[:8], panel)
                self.assertIn("işletim sistemi süreç", panel)
                self.assertEqual(source.read_bytes(), before)
                # Change the fixture's actual saved state, not its UI cache.
                with colony._db() as db:
                    db.execute("UPDATE colony_agents SET state='active' WHERE id=?", (child,))
                changed = source.read_bytes()
                fixture.run()
                self.assertFalse(fixture.exception, fixture.exception)
                self.assertIn("2 etkin", overview()[0])
                self.assertIn("0 pasif", overview()[0])
                self.assertEqual(source.read_bytes(), changed)
                fixture.session_state["signed_in"] = False
                fixture.run()
                self.assertFalse(fixture.exception, fixture.exception)
                self.assertEqual(overview(), [])
                model.assert_not_called()
            self.assertEqual(source.read_bytes(), changed)

