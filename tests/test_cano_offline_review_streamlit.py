"""This optional test drives the actual Streamlit widgets on a synthetic owner session."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from core.agent_colony import AgentColony

@unittest.skipUnless(find_spec("streamlit"), "Streamlit is not installed")
class OfflineReviewStreamlitTest(unittest.TestCase):
    def test_owner_click_offline_and_revocation(self):
        from streamlit.testing.v1 import AppTest
        with TemporaryDirectory() as temp:
            path=Path(temp)/"fixture.sqlite3"
            colony=AgentColony(path)
            agent=colony.create_founder("Tester","synthetic")
            colony.feedback(agent,"task","fixture lesson","evidence")
            colony.feedback(agent,"task2","accepted","evidence",accepted=True)
            before=path.read_bytes()
            test=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_review_panel import render_offline_review
c=AgentColony({str(path)!r})
def no_model(*args, **kwargs):
    raise AssertionError("unexpected model call")
c.run=no_model
render_offline_review(st,c,{agent!r},owner_key="synthetic" if st.session_state.get("signed_in",True) else None)
""").run()
            self.assertFalse(test.exception)
            self.assertEqual(len(test.button),1)
            self.assertFalse(test.success)
            test.button[0].click().run()
            self.assertFalse(test.exception)
            self.assertEqual(len(test.success),1)
            self.assertIn("1 bekleyen, 1 kabul",test.success[0].value)
            self.assertIn("0 model çağrısı",test.success[0].value)
            self.assertEqual(before,path.read_bytes())
            test.run()
            self.assertIn("Yeni modelsiz denetim",test.button[0].label)
            test.session_state["signed_in"]=False
            test.run()
            self.assertFalse(test.exception)
            self.assertFalse(test.button)
            self.assertFalse(test.success)

    def test_offline_hook_precedes_model_unavailable_guard(self):
        path=Path(__file__).resolve().parents[1]/"core"/"colony_panel.py"
        code=path.read_text(encoding="utf8")
        self.assertLess(code.index("render_offline_workspace(st, colony, selected, owner_key=owner_key)"),
                        code.index("        if answer is None:"))
