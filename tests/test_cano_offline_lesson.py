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


    def test_approved_graph_persistence_scope_and_withdrawal(self):
        import core.cano_offline_lesson as module
        self.assertTrue(hasattr(module,"read_approved_knowledge_graph"),"Approved knowledge graph missing")
        extra=self.c.feedback(self.a,TASK,"Kalibre edilmiş teraziyi kullan.","second evidence",accepted=True)
        before=self.path.read_bytes()
        reopened=AgentColony(self.path)
        with patch.object(socket,"socket",side_effect=AssertionError("network")),patch.object(
                reopened,"run",side_effect=AssertionError("provider called")):
            graph=module.read_approved_knowledge_graph(reopened,self.a,limit=10)
        self.assertEqual(graph["provider_calls"],0)
        self.assertFalse(graph["truncated"])
        self.assertFalse(graph["independently_verified"])
        self.assertEqual(len(graph["nodes"]),4)
        self.assertEqual(len(graph["edges"]),4)
        self.assertEqual({e["feedback_id"] for e in graph["edges"]},{self.item,extra})
        self.assertEqual({n["kind"] for n in graph["nodes"]},{"task","lesson","evidence"})
        self.assertNotIn("hidden evidence",str(graph))
        self.assertEqual(before,self.path.read_bytes())
        self.assertTrue(module.read_approved_knowledge_graph(reopened,self.a,limit=1)["truncated"])
        self.c.withdraw_feedback(self.a,self.item,approved=True)
        new=module.read_approved_knowledge_graph(reopened,self.a,limit=10)
        self.assertEqual({e["feedback_id"] for e in new["edges"]},{extra})
        self.assertNotEqual(graph["sha256"],new["sha256"])
        self.assertEqual(module.read_approved_knowledge_graph(reopened,"missing",limit=10)["nodes"],[])
        with self.assertRaises(ValueError):
            module.read_approved_knowledge_graph(reopened,self.a,limit=True)


    def test_model_free_coverage_counts_conflicts_and_withdrawals(self):
        from core.cano_offline_lesson import audit_approved_lesson_coverage
        self.c.feedback(self.a,TASK,"Kalibre edilmiş teraziyi kullan.","second evidence",accepted=True)
        conflict=self.c.feedback(self.a,TASK,"Different approved instruction","fresh evidence",accepted=True)
        self.c.feedback(self.a,"Other task","Independent lesson","evidence",accepted=True)
        before=self.path.read_bytes()
        with patch.object(socket,"socket",side_effect=AssertionError("network")), patch.object(
                self.c,"run",side_effect=AssertionError("model called")):
            result=audit_approved_lesson_coverage(self.c,self.a,limit=10)
        self.assertEqual(result,{"tasks_checked":2,"unambiguous_tasks":1,"conflicting_tasks":1,
                                 "truncated":False,"provider_calls":0})
        self.assertEqual(before,self.path.read_bytes())
        self.c.withdraw_feedback(self.a,conflict,approved=True)
        result=audit_approved_lesson_coverage(self.c,self.a,limit=10)
        self.assertEqual((result["unambiguous_tasks"],result["conflicting_tasks"]),(2,0))
        self.assertEqual(audit_approved_lesson_coverage(self.c,"missing")["tasks_checked"],0)
        bounded=audit_approved_lesson_coverage(self.c,self.a,limit=1)
        self.assertTrue(bounded["truncated"])
        self.assertEqual(bounded["tasks_checked"],1)
        with self.assertRaises(ValueError):
            audit_approved_lesson_coverage(self.c,self.a,limit=True)


    def test_model_free_benchmark_measures_correctness_and_abstention(self):
        from core import cano_offline_lesson as module
        self.assertTrue(hasattr(module,"benchmark_offline_retrieval"),"Retrieval benchmark missing")
        self.c.feedback(self.a,"Conflict","First lesson","evidence",accepted=True)
        self.c.feedback(self.a,"Conflict","Second lesson","evidence",accepted=True)
        cases=[
            {"task":TASK,"expected_status":"found","expected_lesson":"Kalibre edilmiş teraziyi kullan."},
            {"task":"Missing","expected_status":"no_match"},
            {"task":"Conflict","expected_status":"ambiguous"},
            {"task":"Wrong","expected_status":"found","expected_lesson":"Expected lesson"},
        ]
        before=self.path.read_bytes()
        with patch.object(socket,"socket",side_effect=AssertionError("network")),patch.object(
                self.c,"run",side_effect=AssertionError("model called")):
            result=module.benchmark_offline_retrieval(self.c,self.a,cases)
        self.assertEqual(result["total"],4)
        self.assertEqual(result["passed"],3)
        self.assertEqual(result["baseline_passed"],1)
        self.assertEqual(result["correct_hits"],1)
        self.assertEqual(result["correct_abstentions"],2)
        self.assertEqual(result["missed_hits"],1)
        self.assertEqual(result["provider_calls"],0)
        self.assertNotIn(TASK,str(result))
        self.assertNotIn("Expected lesson",str(result))
        self.assertEqual(before,self.path.read_bytes())
        self.c.withdraw_feedback(self.a,self.item,approved=True)
        self.assertEqual(module.benchmark_offline_retrieval(self.c,self.a,cases)["passed"],2)
        for invalid in ([],[cases[0],cases[0]],[{"task":"x","expected_status":"found"}],
                        [{"task":"x","expected_status":"no_match","expected_lesson":"x"}]):
            with self.assertRaises(ValueError):
                module.benchmark_offline_retrieval(self.c,self.a,invalid)


    def test_retrieval_benchmark_panel_explicit_request_and_signout(self):
        import json
        from importlib.util import find_spec
        if not find_spec("streamlit"): self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_retrieval_benchmark
c=AgentColony({str(self.path)!r})
def no_model(*a,**k): raise AssertionError("called model")
c.run=no_model
render_offline_retrieval_benchmark(st,c,{self.a!r},owner_key="fixture" if st.session_state.get("signed_in",True) else None)
""").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.json)
        raw=json.dumps([{"task":TASK,"expected_status":"found","expected_lesson":"Kalibre edilmiş teraziyi kullan."}])
        app.text_area[0].set_value(raw);app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(json.loads(app.json[0].value)["passed"],1)
        app.text_area[0].set_value('[{"task":"x","task":"y","expected_status":"no_match"}]')
        app.button[0].click().run()
        self.assertTrue(app.error)
        self.assertFalse(app.json)
        app.session_state["signed_in"]=False
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button)
        self.assertFalse(app.json)
