import socket
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from core.agent_colony import AgentColony
from core.cano_offline_lesson import find_offline_lesson, render_offline_lesson

TASK="Kütleyi gram cinsinden denetle."

class OfflineLessonTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"fixture.sqlite3"
        self.c=AgentColony(self.path)
        self.a=self.c.create_founder("fixture","synthetic")
        with self.c._db() as db:
            db.execute("INSERT INTO colony_agents VALUES (?,?,?,?,?,?,?)",
                       ("another",self.a,1,"test","fixture","active","2026-12-03"))
        self.item=self.c.feedback(self.a,TASK,"Kalibre edilmiş teraziyi kullan.","evidence",accepted=True)
        self.c.feedback(self.a,TASK,"not approved","hidden evidence",accepted=False)
        self.c.feedback("another",TASK,"some other agent's lesson","hidden evidence",accepted=True)

    def test_exact_result_has_source_no_model_and_leaves_db_unchanged(self):
        before=self.path.read_bytes()
        with patch.object(socket,"socket",side_effect=AssertionError("network")), patch.object(
                self.c,"run",side_effect=AssertionError("model called")):
            hit=find_offline_lesson(self.c,self.a,"  "+TASK+" ")
        self.assertEqual(hit["status"],"found")
        self.assertEqual(hit["feedback_id"],self.item)
        self.assertEqual(hit["lesson"],"Kalibre edilmiş teraziyi kullan.")
        self.assertEqual(hit["provider_calls"],0)
        self.assertEqual(hit["evidence"],"evidence")
        self.assertFalse(hit["evidence_excerpt"])
        self.assertEqual(before,self.path.read_bytes())

    def test_near_match_abstains_and_withdrawal_applies_immediately(self):
        for t in (TASK.replace("gram","kilogram"), TASK[:-1], TASK.lower()):
            self.assertEqual(find_offline_lesson(self.c,self.a,t)["status"],"no_match")
        self.c.withdraw_feedback(self.a,self.item,approved=True)
        ans=find_offline_lesson(self.c,self.a,TASK)
        self.assertEqual(ans["status"],"no_match")
        self.assertNotIn("lesson",ans)

    def test_conflicting_exact_lessons_never_arbitrarily_choose(self):
        self.c.feedback(self.a,TASK,"Different approved instruction","fresh evidence",accepted=True)
        r=find_offline_lesson(self.c,self.a,TASK)
        self.assertEqual(r,{"status":"ambiguous","provider_calls":0})

    def test_past_first_queue_page_and_duplicate_agreements(self):
        self.c.feedback(self.a,TASK,"Kalibre edilmiş teraziyi kullan.","independent evidence",accepted=True)
        for i in range(63):
            self.c.feedback(self.a,f"other task {i}","different fixture text","evidence",accepted=True)
        r=find_offline_lesson(self.c,self.a,TASK)
        self.assertEqual((r["status"],r["feedback_id"]),("found",self.item))
        self.assertEqual(r["evidence"],"evidence")
        self.c.withdraw_feedback(self.a,self.item,approved=True)
        self.assertEqual(find_offline_lesson(self.c,self.a,TASK)["evidence"],"independent evidence")

    def test_streamlit_exact_lookup_and_signout(self):
        from importlib.util import find_spec
        if not find_spec("streamlit"): self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_lesson import render_offline_lesson
c=AgentColony({str(self.path)!r})
def no_model(*a,**k): raise AssertionError("called model")
c.run=no_model
render_offline_lesson(st,c,{self.a!r},owner_key="fixture" if st.session_state.get("signed_in",True) else None)
""").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.text)
        app.text_input[0].set_value(TASK);app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.text[0].value,"Kalibre edilmiş teraziyi kullan.")
        self.assertEqual(app.text[1].value,"evidence")
        self.assertEqual(len(app.text),2)
        app.session_state["signed_in"]=False
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button)
        self.assertFalse(app.text)
