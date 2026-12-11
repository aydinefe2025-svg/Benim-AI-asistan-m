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
            self.assertEqual(app.selectbox[0].options,["Ders kuyruğu","Öğrenme makbuzu","Onaylı ders bul","Ölçüm hesabı","İki CSV\'yi karşılaştır","Gelişmiş motorlar","Onaylı bilgi grafiği","Modelsiz başarı ölçümü","Motor işlem zinciri","Görsel dosya analizi","Referans görsel eşleştirme"])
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
            app.selectbox[0].select("Onaylı bilgi grafiği").run()
            app.button[0].click().run()
            import json
            self.assertFalse(app.exception)
            graph=json.loads(app.json[0].value)
            self.assertEqual(len(graph["edges"]),4)
            self.assertNotIn("not available",str(graph))
            self.assertEqual(graph["provider_calls"],0)
            app.selectbox[0].select("Modelsiz başarı ölçümü").run()
            self.assertFalse(app.json)
            app.text_area[0].set_value(json.dumps([
                {"task":"first","expected_status":"found","expected_lesson":"read the scale"},
                {"task":"waiting","expected_status":"no_match"},
            ]))
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            measured=json.loads(app.json[0].value)
            self.assertEqual((measured["passed"],measured["total"],measured["baseline_passed"]),(2,2,1))
            self.assertEqual(measured["provider_calls"],0)
            app.selectbox[0].select("Ders kuyruğu").run()
            self.assertIn("0 model",app.success[0].value)
            self.assertEqual(before,path.read_bytes())
            app.session_state["signed_in"]=False
            app.run()
            self.assertFalse(app.exception)
            self.assertFalse(app.button)
            self.assertFalse(app.selectbox)
            self.assertFalse(app.success)

    @unittest.skipUnless(find_spec("streamlit"), "Streamlit not installed")
    def test_advanced_tools_in_real_owner_workspace(self):
        import json
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private-copy.sqlite3"
            c=AgentColony(path);a=c.create_founder("Fixture","isolated")
            before=path.read_bytes()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{a!r},owner_key=st.session_state.get("owner","fixture-owner"))
""")
            cases=[
                ("solve_linear",[3,2,7],"5/3"),
                ("compare_model_measurements",[["c"],[["A","c",1,True,2,1],["A","c",2,True,4,1]],2,100],
                 {"ranked":["A"],"models":{"A":{"both_passed":1,"total_cases":1,"total_cost":2,"mean_latency_ms":"3","eligible":True}},
                  "actual_calls":0,"measurements_verified":False}),
                ("synthesize",[[["x","a","1"],["x","b","2"]]],{"x":{"status":"conflict","values":{"1":["a"],"2":["b"]}}}),
                ("select_model",[[["a",9,10,50,1]],1,80],"a"),
                ("simulate_cooling",[100,20,50,2],["100","60","40"]),
                ("diagnose",[{"storage":False}],["storage"]),
                ("optimize_integer",[12,-5,10],[10,4]),
                ("optimize_portfolio",[[["a",6,9],["b",5,8],["c",5,8]],10],{"selected":["b","c"],"cost":10,"value":16}),
                ("knowledge_path",[[["a","b"],["b","c"]],"a","c"],["a","b","c"]),
                ("plan_resources",[[["a",2,3],["b",2,3]],3,4],[["a"],["b"]]),
                ("rank_inventions",[[["a",3,4,5]]],[["a",12]]),
                ("record_failure",[{"motor:timeout":1},"motor","timeout"],{"motor:timeout":2}),
                ("audit_evidence_intervals",[[["x","a","mm",1,3],["x","b","mm",2,4]]],
                 {"x":{"unit":"mm","status":"compatible","intersection":[2,3],"sources":[["a",1,3],["b",2,4]]}}),
                ("interval_difference",[[10,12],[3,5]],{"difference":[5,9],"relation":"above"}),
                ("causal_hypothesis_path",[[["a","b","s1"],["b","c","s2"]],"a","c"],
                 {"status":"hypothesis_path","causation_verified":False,"path":["a","b","c"],"links":[["a","b",["s1"]],["b","c",["s2"]]]}),
                ("pareto_front",[[["a",3,9,4],["b",5,11,2],["c",4,8,5]],6,5],["a","b"]),
                ("design_factorial_experiment",[[["x",1,2]],1,42],
                 [{"block":1,"run":1,"levels":{"x":2}},{"block":1,"run":2,"levels":{"x":1}}]),
                ("validate_affine_twin",[[["a",0,1],["b",1,3]],[["c",2,5],["d",3,8]],1],
                 {"slope":"2","intercept":"1","mae":"1/2","max_abs_error":"1","within_tolerance":True,
                  "holdout":[["c","5","0"],["d","7","1"]]}),
                ("assess_task_readiness",[[["a","accepted",0,0],["b","pending",5,0]],[["a","b"]],0],
                 {"ready":["b"],"waiting":{},"blocked":{},"expired":[],"running":[],
                  "review_pending":[],"accepted":["a"],"failed":[],"cancelled":[],
                  "provider_calls":0,"execution_authorized":False}),
                ("plan_dependency_resources",[[["a",2,1,1,0],["b",3,1,1,0]],[["a","b"]],2,2,0],
                 {"estimated_duration":5,"batches":[{"jobs":["a"],"duration":2,"cpu":1,"memory":1,"gpu":0},
                                                      {"jobs":["b"],"duration":3,"cpu":1,"memory":1,"gpu":0}]}),
            ]
            def choose(label):
                app.selectbox[1].select(label).run()
                self.assertFalse(app.exception,app.exception)
            def submit(raw):
                app.text_area[0].set_value(raw)
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
            with patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.run()
                app.selectbox[0].select("Gelişmiş motorlar").run()
                self.assertFalse(app.exception,app.exception)
                self.assertEqual(len(app.selectbox[1].options),29)
                for action,args,expected in cases:
                    choose(action)
                    submit(json.dumps(args))
                    self.assertEqual(len(app.json),1)
                    self.assertEqual(json.loads(app.json[0].value)["result"],expected)
                    self.assertEqual(json.loads(app.json[0].value)["provider_calls"],0)
                import base64
                from io import BytesIO
                from PIL import Image
                def template_image(rows):
                    image=Image.new("L",(len(rows[0]),len(rows)))
                    image.putdata([v for row in rows for v in row])
                    buf=BytesIO()
                    image.save(buf,format="PNG")
                    return base64.b64encode(buf.getvalue()).decode("ascii")
                shape=template_image([[255,0],[255,255]])
                other=template_image([[255,255],[0,255]])
                choose("sequence_neighbor")
                submit('[["kes","ölç","birleştir"],"birleştir","before"]')
                self.assertEqual(json.loads(app.json[0].value)["result"],{"status":"resolved","answer":"ölç"})
                choose("resolve_structured_decision")
                submit('[{"temperature":92},[["dur","temperature",">",80],["çalış","temperature","<=",80]]]')
                self.assertEqual(json.loads(app.json[0].value)["result"]["answer"],"dur")
                choose("recognize_image_template")
                submit(json.dumps([shape,[["L",shape],["other",other]],128,"bright",5,5]))
                self.assertEqual(json.loads(app.json[0].value)["result"]["label"],"L")
                submit(json.dumps([shape,[["A",shape],["B",shape]],128,"bright",5,5]))
                self.assertEqual(json.loads(app.json[0].value)["result"]["status"],"ambiguous")
                self.assertIsNone(json.loads(app.json[0].value)["result"]["label"])
                submit(json.dumps(["bad!",[["A",shape]],128,"bright",5,5]))
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                choose("analyze_small_image")
                submit(json.dumps(["iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNIAQAAZgBleqDGkgAAAABJRU5ErkJggg=="]))
                image_result=json.loads(app.json[0].value)["result"]
                self.assertEqual(image_result["mean_luma"],"100")
                self.assertEqual(image_result["histogram"][100],1)
                submit('["invalid!"]')
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                choose("solve_linear_system")
                submit('[[[2,1],[1,-1]],[7,2]]')
                self.assertEqual(json.loads(app.json[0].value)["result"],
                                 {"status":"unique","solution":["3","1"]})
                choose("audit_hypotheses")
                submit('[[["x","s1","mm",10,12]],[["A","x","mm",11,13],["B","x","mm",0,2]]]')
                hypotheses=json.loads(app.json[0].value)["result"]
                self.assertEqual(hypotheses["hypotheses"]["A"]["status"],"not_refuted")
                self.assertEqual(hypotheses["hypotheses"]["B"]["status"],"contradicted")
                self.assertFalse(hypotheses["independently_verified"])
                choose("simulate_composite_heat_2d")
                submit('[[[100,0],[100,0]],[[1000,3000],[1000,3000]],[[1000,2000],[1000,2000]],10,10,10,1]')
                composite=json.loads(app.json[0].value)["result"]
                self.assertEqual(composite["temperature"],[[85.0,7.5],[85.0,7.5]])
                self.assertLess(composite["energy_error_j_per_m"],1e-10)
                submit('[[[20,20],[20,20]],[[1000,1000],[1000,1000]],[[1000,1000],[1000,1000]],10,10,1000,100,[[2000,2000],[2000,2000]],0,20]')
                self.assertEqual(len(app.json),1)
                extended=json.loads(app.json[0].value)["result"]
                self.assertAlmostEqual(extended["temperature"][0][0],22.0,places=10)
                self.assertAlmostEqual(extended["source_energy_j_per_m"],0.8,places=10)
                self.assertLess(extended["energy_error_j_per_m"],1e-9)
                self.assertEqual(json.loads(app.json[0].value)["provider_calls"],0)
                submit('[[[20,20],[20,20]],[[1000,1000],[1000,1000]],[[1000,1000],[1000,1000]],10,10,1000,1,[[0,0],[0,0]],1000000,20]')
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                choose("simulate_heat_field_2d")
                submit('[[[100,0],[0,0]],1,1,1000,100,1]')
                heat=json.loads(app.json[0].value)["result"]
                self.assertEqual(heat["temperature"],[[80.0,10.0],[10.0,0.0]])
                self.assertLess(heat["conservation_error"],1e-10)
                choose("simulate_heat_1d")
                submit('[40,400,100,100]')
                result=json.loads(app.json[0].value)["result"]
                self.assertEqual(len(result["temperature"]),41)
                self.assertLess(result["max_abs_error"],0.0001)
                submit('[100,1,1000,1000]')
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                choose("solve_linear")
                submit('[true,2,7]')
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                submit('[3,2,7]')
                self.assertTrue(app.json)
                app.session_state["owner"]="another-owner"
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.json)
                app.session_state["owner"]=None
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.selectbox)
                self.assertFalse(app.json)
                provider.assert_not_called()
            self.assertEqual(before,path.read_bytes())


    @unittest.skipUnless(find_spec("streamlit"), "Streamlit not installed")
    def test_signed_server_journal_workspace_explicit_actions(self):
        import json
        import os
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        from core.cano_advanced_toolkit import PostgresFailureJournal
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private-copy.sqlite3"
            c=AgentColony(path); agent=c.create_founder("Fixture","isolated")
            before=path.read_bytes()
            owner_a="oidc_"+"a"*64
            owner_b="oidc_"+"b"*64
            url="postgresql://memory_runtime_app:synthetic@localhost/fixture"
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get("owner",{owner_a!r}))
""")
            class FixtureJournal:
                def __init__(self,owner): self.owner=owner
                def counts(self): return dict(data.get(self.owner,{}))
                def record(self,event,component,reason):
                    if event=="invalid":
                        raise ValueError("synthetic private error")
                    data[self.owner]={"motor:timeout":1}
                    return self.counts()
            data={}
            def create(dsn,*,owner_key):
                self.assertEqual(dsn,url)
                return FixtureJournal(owner_key)
            with patch.dict(os.environ,{"MEMORY_DATABASE_URL":url,"CANO_OWNER_PROOF_MODE":"required"}), \
                    patch("core.cano_advanced_toolkit.PostgresFailureJournal",side_effect=create) as factory, \
                    patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.run()
                app.selectbox[0].select("Kalıcı hata hafızası").run()
                self.assertFalse(app.exception,app.exception)
                factory.assert_not_called()
                self.assertEqual(len(app.button),2)
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertEqual(json.loads(app.json[0].value)["result"],{})
                for field,value in zip(app.text_input,("event-1","motor","timeout")):
                    field.set_value(value)
                app.button[1].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertEqual(json.loads(app.json[0].value)["result"],{"motor:timeout":1})
                app.text_input[0].set_value("invalid")
                app.button[1].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertTrue(app.error)
                self.assertNotIn("synthetic private error",app.error[0].value)
                self.assertFalse(app.json)
                app.session_state["owner"]=owner_b
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.json)
                app.selectbox[0].select("Kalıcı hata hafızası").run()
                app.button[0].click().run()
                self.assertEqual(json.loads(app.json[0].value)["result"],{})
                app.session_state["owner"]="fixture-owner"
                app.run()
                self.assertNotIn("Kalıcı hata hafızası",app.selectbox[0].options)
                app.session_state["owner"]=owner_a
                with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"off"}):
                    app.run()
                    self.assertNotIn("Kalıcı hata hafızası",app.selectbox[0].options)
                with patch.dict(os.environ,{"MEMORY_DATABASE_URL":"","DATABASE_URL":url}):
                    app.run()
                    self.assertNotIn("Kalıcı hata hafızası",app.selectbox[0].options)
                provider.assert_not_called()
            self.assertEqual(path.read_bytes(),before)


class BoundedWorkflowAndUploadTests(unittest.TestCase):
    def test_explicit_workflow_composes_results_and_rejects_unsafe_structure(self):
        import json
        from core import cano_offline_workspace as m
        self.assertTrue(hasattr(m,"run_bounded_workflow"),"Bounded workflow missing")
        steps=[
            {"id":"first","tool":"interval_difference","args":[[10,12],[3,5]]},
            {"id":"second","tool":"interval_difference","args":[{"ref":"first","field":"difference"},[1,2]]}]
        expected={"steps":[{"id":"first","tool":"interval_difference","result":{"difference":[5,9],"relation":"above"}},
                           {"id":"second","tool":"interval_difference","result":{"difference":[3,8],"relation":"above"}}],
                  "provider_calls":0}
        self.assertEqual(m.run_bounded_workflow(json.dumps(steps)),expected)
        self.assertEqual(m.run_bounded_workflow(json.dumps(steps)),expected)
        from unittest.mock import patch
        first=steps[0]
        for bad in ([],[first,first],[first,{"id":"x","tool":"PostgresFailureJournal","args":[]}],
                    [first,{"id":"x","tool":"interval_difference","args":[{"ref":"later"},[1,2]]}],
                    [first,{"id":"x","tool":"interval_difference","args":[]}],
                    [first,{"id":"x","tool":"interval_difference","args":[{"ref":"first","field":"difference","extra":1},[1,2]]}],
                    [dict(first,id=str(i)) for i in range(9)]):
            with self.subTest(bad=bad),patch.dict(m._ADVANCED_TOOLS,{"interval_difference":(
                    lambda *_:self.fail("Executed before structural validation"),[[],[]],"fixture")}):
                with self.assertRaises(ValueError):
                    m.run_bounded_workflow(json.dumps(bad))
        for raw in ('[{"id":"x","id":"y","tool":"interval_difference","args":[[0,1],[0,1]]}]',
                    " "*16001):
            with self.assertRaises(ValueError):
                m.run_bounded_workflow(raw)
        with self.assertRaises(ValueError):
            m.run_bounded_workflow(json.dumps([first,{"id":"x","tool":"interval_difference","args":[{"ref":"first","field":"missing"},[1,2]]}]))

    def test_bounded_workflow_combines_existing_pure_engines(self):
        import json
        from core.cano_offline_workspace import run_bounded_workflow
        steps=[
            {"id":"linear","tool":"solve_linear_system","args":[[[2,1],[1,-1]],[7,2]]},
            {"id":"calibration","tool":"validate_affine_twin","args":[[["a",0,1],["b",1,3]],[["c",2,5],["d",3,7]],0]},
            {"id":"measure","tool":"compare_model_measurements","args":[["case"],[["A","case",1,True,2,1],["A","case",2,True,4,1]],2,100]},
            {"id":"ready","tool":"assess_task_readiness","args":[[["a","pending",8,0],["b","pending",4,0]],[],0]},
            {"id":"order","tool":"sequence_neighbor","args":[{"ref":"ready","field":"ready"},"b","before"]},
            {"id":"rules","tool":"resolve_structured_decision","args":[{"temperature":92},[["stop","temperature",">",80]]]},
            {"id":"resources","tool":"plan_dependency_resources","args":[[["a",2,1,1,0],["b",3,1,1,0]],[["a","b"]],2,2,0]},
            {"id":"experiment","tool":"design_factorial_experiment","args":[[["temperature",20,40]],2,42]},
        ]
        receipt=run_bounded_workflow(json.dumps(steps))
        self.assertEqual(receipt["provider_calls"],0)
        result={s["id"]:s["result"] for s in receipt["steps"]}
        self.assertEqual(result["linear"],{"status":"unique","solution":["3","1"]})
        self.assertEqual(result["calibration"]["max_abs_error"],"0")
        self.assertTrue(result["calibration"]["within_tolerance"])
        self.assertEqual(result["measure"]["ranked"],["A"])
        self.assertFalse(result["measure"]["measurements_verified"])
        self.assertEqual(result["ready"]["ready"],["a","b"])
        self.assertFalse(result["ready"]["execution_authorized"])
        self.assertEqual(result["order"],{"status":"resolved","answer":"a"})
        self.assertEqual(result["rules"]["answer"],"stop")
        self.assertEqual(result["resources"]["estimated_duration"],5)
        self.assertEqual(len(result["experiment"]),4)
        self.assertEqual(receipt,run_bounded_workflow(json.dumps(steps)))

    def test_bounded_workflow_composes_eight_more_pure_engines(self):
        import json
        from core.cano_offline_workspace import run_bounded_workflow
        steps=[
            {"id":"cool","tool":"simulate_cooling","args":[100,20,50,3]},
            {"id":"model","tool":"select_model","args":[[["A",9,10,20,1],["B",10,10,50,2]],1,80]},
            {"id":"budget","tool":"optimize_portfolio","args":[[["a",6,9],["b",5,8],["c",5,8]],10]},
            {"id":"resources","tool":"plan_resources","args":[[["a",2,3],["b",2,3]],3,4]},
            {"id":"rank","tool":"rank_inventions","args":[[["a",3,4,5],["b",5,4,4]]]},
            {"id":"failure","tool":"record_failure","args":[{},"motor","timeout"]},
            {"id":"hypotheses","tool":"audit_hypotheses","args":[[["x","s1","mm",10,12]],[["A","x","mm",11,13],["B","x","mm",0,2]]]},
            {"id":"causal","tool":"causal_hypothesis_path","args":[[["x","y","s1"],["y","z","s2"]],"x","z"]},
        ]
        receipt=run_bounded_workflow(json.dumps(steps))
        r={s["id"]:s["result"] for s in receipt["steps"]}
        self.assertEqual(r["cool"],["100","60","40","30"])
        self.assertEqual(r["model"],"A")
        self.assertEqual(r["budget"],{"selected":["b","c"],"cost":10,"value":16})
        self.assertEqual(r["resources"],[["a"],["b"]])
        self.assertEqual(r["rank"],[["b",13],["a",12]])
        self.assertEqual(r["failure"],{"motor:timeout":1})
        self.assertEqual(r["hypotheses"]["hypotheses"]["B"]["status"],"contradicted")
        self.assertFalse(r["hypotheses"]["independently_verified"])
        self.assertEqual(r["causal"]["path"],["x","y","z"])
        self.assertFalse(r["causal"]["causation_verified"])
        self.assertEqual(receipt["provider_calls"],0)

    def test_workflow_supports_stable_thermal_benchmarks_and_rejects_unstable(self):
        import json
        from core.cano_offline_workspace import run_bounded_workflow
        steps=[
            {"id":"heat1","tool":"simulate_heat_1d","args":[40,400,100,100]},
            {"id":"heat2","tool":"simulate_heat_field_2d","args":[[[100,0],[0,0]],1,1,1000,100,1]},
            {"id":"composite","tool":"simulate_composite_heat_2d","args":[[[100,0],[100,0]],[[1000,3000],[1000,3000]],[[1000,2000],[1000,2000]],10,10,10,1]},
        ]
        r={s["id"]:s["result"] for s in run_bounded_workflow(json.dumps(steps))["steps"]}
        self.assertLess(r["heat1"]["max_abs_error"],0.001)
        self.assertAlmostEqual(r["heat2"]["final_mean"],25)
        self.assertLess(r["composite"]["energy_error_j_per_m"],1e-9)
        steps[0]["args"]=[40,1,100,100]
        with self.assertRaises(ValueError):
            run_bounded_workflow(json.dumps(steps))

    def test_single_motor_rejects_overflow_and_deep_json_before_dispatch(self):
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from contextlib import nullcontext
        from core import cano_offline_workspace as m
        for raw in ('[1e999,2,3]', '['+'['*80+'0'+']'*80+',2,3]'):
            with self.subTest(raw=raw):
                st=Mock()
                st.selectbox.return_value="solve_linear"
                st.form.return_value=nullcontext()
                st.text_area.return_value=raw
                st.form_submit_button.return_value=True
                fn=Mock(return_value="unexpected")
                with patch.dict(m._ADVANCED_TOOLS,{"solve_linear":(fn,[3,2,7],"fixture")}):
                    m.render_advanced_workspace(st,SimpleNamespace(path="fixture.sqlite"),"fixture",owner_key="fixture-owner")
                fn.assert_not_called()
                st.error.assert_called_once()
                st.json.assert_not_called()

    def test_heavy_local_engines_share_nonblocking_admission_gate(self):
        from core import cano_offline_workspace as m
        with m._LOCAL_VISION_LOCK:
            for gate in (m._LOCAL_ASR_LOCK,m._LOCAL_STEP_LOCK,m._BROWSER_READER_LOCK):
                acquired=gate.acquire(blocking=False)
                if acquired:
                    gate.release()
                self.assertFalse(acquired,"Concurrent heavy runtime admitted")
        self.assertTrue(m._LOCAL_ASR_LOCK.acquire(blocking=False))
        m._LOCAL_ASR_LOCK.release()

    def test_bounded_workflow_rejects_nonfinite_and_deep_json_before_dispatch(self):
        from unittest.mock import patch
        from core import cano_offline_workspace as m
        first='{"id":"first","tool":"interval_difference","args":[[10,12],[3,5]]}'
        for invalid in ('1e999','['*80+'0'+']'*80):
            raw='['+first+',{"id":"second","tool":"interval_difference","args":['+invalid+',[1,2]]}]'
            with self.subTest(invalid=invalid),patch.dict(m._ADVANCED_TOOLS,{"interval_difference":(
                    lambda *_:self.fail("Executed before JSON validation"),[[],[]],"fixture")}):
                with self.assertRaises(ValueError):
                    m.run_bounded_workflow(raw)

    def test_direct_image_upload_decodes_real_pixels_with_byte_limit(self):
        from io import BytesIO
        from PIL import Image
        from core import cano_offline_workspace as m
        self.assertTrue(hasattr(m,"analyze_uploaded_image"),"Direct image upload missing")
        image=Image.new("RGB",(2,1),(40,40,40))
        buf=BytesIO()
        image.save(buf,format="PNG")
        data=buf.getvalue()
        class Upload:
            def __init__(self,raw,size=None):
                self.raw=raw
                self.size=len(raw) if size is None else size
                self.reads=0
            def getvalue(self):
                self.reads+=1
                return self.raw
        upload=Upload(data)
        result=m.analyze_uploaded_image(upload)
        self.assertEqual((result["format"],result["width"],result["height"],result["mean_luma"]),("PNG",2,1,"40"))
        self.assertEqual(upload.reads,1)
        self.assertEqual(result["provider_calls"],0)
        oversized=Upload(data,1048577)
        with self.assertRaises(ValueError):
            m.analyze_uploaded_image(oversized)
        self.assertEqual(oversized.reads,0)
        for bad in (Upload(b"not image"),Upload(data,size=1),None):
            with self.assertRaises(ValueError):
                m.analyze_uploaded_image(bad)

    @unittest.skipUnless(find_spec("streamlit"),"Streamlit not installed")
    def test_workflow_view_explicit_submit_and_owner_switch(self):
        import json
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private.sqlite3"
            c=AgentColony(path);a=c.create_founder("Fixture","isolated")
            before=path.read_bytes()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{a!r},owner_key=st.session_state.get("owner","owner-a"))
""").run()
            with patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                self.assertIn("Motor işlem zinciri",app.selectbox[0].options)
                self.assertIn("Görsel dosya analizi",app.selectbox[0].options)
                app.selectbox[0].select("Motor işlem zinciri").run()
                self.assertFalse(app.json)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertEqual(json.loads(app.json[0].value)["steps"][-1]["result"]["difference"],[3,8])
                app.text_area[0].set_value('[{"id":"bad","tool":"exec","args":[]}]')
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                app.session_state["owner"]=None
                app.run()
                self.assertFalse(app.button)
                self.assertFalse(app.json)
                provider.assert_not_called()
            self.assertEqual(path.read_bytes(),before)


    @unittest.skipUnless(find_spec("streamlit"),"Streamlit not installed")
    def test_image_widget_upload_submit_reject_and_owner_isolation(self):
        import json
        from io import BytesIO
        from PIL import Image
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        def encoded(fmt,value):
            buffer=BytesIO()
            Image.new("L",(2,2),value).save(buffer,format=fmt)
            return buffer.getvalue()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private.sqlite3"
            colony=AgentColony(path)
            agent=colony.create_founder("Fixture","isolated")
            before=path.read_bytes()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get("owner","owner-a"))
""").run()
            with patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.selectbox[0].select("Görsel dosya analizi").run()
                self.assertFalse(app.exception)
                self.assertFalse(app.json)
                app.file_uploader[0].set_value(("unsubmitted.png",encoded("PNG",37),"image/png"))
                app.run()
                self.assertFalse(app.exception)
                self.assertFalse(app.json)
                for fmt,ext,mime,value in (("PNG","png","image/png",37),("JPEG","jpg","image/jpeg",82)):
                    # Forms submit the upload and button in the same rerun.
                    # AppTest may not retain staged upload bytes across runs.
                    app.file_uploader[0].set_value(("fixture."+ext,encoded(fmt,value),mime))
                    app.button[0].click().run()
                    self.assertFalse(app.exception,app.exception)
                    self.assertFalse(app.error,app.error)
                    self.assertEqual(len(app.json),1)
                    result=json.loads(app.json[0].value)
                    self.assertEqual((result["format"],result["width"],result["height"],result["mean_luma"]),(fmt,2,2,str(value)))
                    self.assertEqual(result["histogram"][value],4)
                    self.assertEqual(result["provider_calls"],0)
                # A real uploaded square, measured via the optional geometry mode.
                app.checkbox[0].check()
                app.file_uploader[0].set_value(("square.png",encoded("PNG",255),"image/png"))
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error,app.error)
                geometry=json.loads(app.json[0].value)
                self.assertEqual(geometry["regions"],[
                    {"area_px":4,"bbox":[0,0,2,2],"perimeter_px":8,"shape":"square"}])
                app.checkbox[0].uncheck()
                for bad in (b"not an image",b"x"*1048577):
                    app.file_uploader[0].set_value(("bad.png",bad,"image/png"))
                    app.button[0].click().run()
                    self.assertFalse(app.exception)
                    self.assertTrue(app.error)
                    self.assertFalse(app.json)
                app.file_uploader[0].set_value(("fixture.png",encoded("PNG",37),"image/png"))
                app.button[0].click().run()
                self.assertTrue(app.json)
                app.session_state["owner"]="owner-b"
                app.run()
                self.assertFalse(app.json)
                app.selectbox[0].select("Görsel dosya analizi").run()
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                app.session_state["owner"]=None
                app.run()
                self.assertFalse(app.button)
                self.assertFalse(app.json)
                provider.assert_not_called()
            self.assertEqual(before,path.read_bytes())



class DirectTemplateUploadTests(unittest.TestCase):
    def test_reference_upload_validates_all_sizes_and_matches_real_png(self):
        from io import BytesIO
        from PIL import Image
        from core import cano_offline_workspace as m
        self.assertTrue(hasattr(m,"recognize_uploaded_templates"),"Reference upload missing")
        def png(values):
            im=Image.new("L",(2,2))
            im.putdata(values)
            buf=BytesIO()
            im.save(buf,format="PNG")
            return buf.getvalue()
        class Upload:
            def __init__(self,name,raw,size=None):
                self.name=name; self.raw=raw
                self.size=len(raw) if size is None else size
                self.reads=0
            def getvalue(self):
                self.reads+=1
                return self.raw
        raw=png([255,0,255,255])
        query=Upload("query.png",raw)
        a=Upload("L.png",raw)
        b=Upload("other.png",png([255,255,0,255]))
        result=m.recognize_uploaded_templates(query,[a,b],128,"bright",5,5)
        self.assertEqual((result["status"],result["label"]),("matched","L.png"))
        self.assertEqual(result["provider_calls"],0)
        self.assertEqual([query.reads,a.reads,b.reads],[1,1,1])
        too_large=Upload("oversize.png",raw,1048577)
        with self.assertRaises(ValueError):
            m.recognize_uploaded_templates(query,[too_large],128,"bright",5,5)
        self.assertEqual(too_large.reads,0)
        self.assertEqual(query.reads,1)
        for refs in ([],[a]*17,[a,Upload("L.png",raw)],[Upload("../x.png",raw)],
                     [Upload("bad.png",b"not a png")]):
            with self.subTest(refs=refs),self.assertRaises(ValueError):
                m.recognize_uploaded_templates(query,refs,128,"bright",5,5)

    @unittest.skipUnless(find_spec("streamlit"),"Streamlit not installed")
    def test_owner_reference_upload_submit_and_isolation(self):
        import json
        from io import BytesIO
        from PIL import Image
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        def png(values):
            im=Image.new("L",(2,2))
            im.putdata(values)
            buf=BytesIO()
            im.save(buf,format="PNG")
            return buf.getvalue()
        raw=png([255,0,255,255])
        other=png([255,255,0,255])
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private.sqlite3"
            c=AgentColony(path); agent=c.create_founder("Fixture","isolated")
            before=path.read_bytes()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get("owner","owner-a"))
""").run()
            with patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.selectbox[0].select("Referans görsel eşleştirme").run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.json)
                app.file_uploader[0].set_value(("query.png",raw,"image/png"))
                app.file_uploader[1].set_value([("L.png",raw,"image/png"),("other.png",other,"image/png")])
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error,app.error)
                self.assertEqual(json.loads(app.json[0].value)["label"],"L.png")
                app.session_state["owner"]="owner-b"
                app.run()
                self.assertFalse(app.json)
                app.selectbox[0].select("Referans görsel eşleştirme").run()
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                app.session_state["owner"]=None
                app.run()
                self.assertFalse(app.selectbox)
                self.assertFalse(app.json)
                provider.assert_not_called()
            self.assertEqual(before,path.read_bytes())


class OwnerSemanticVisionTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("streamlit"),"Streamlit not installed")
    def test_explicit_local_model_submit_owner_gate_and_isolation(self):
        import json
        import os
        from io import BytesIO
        from PIL import Image
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        label="Yerel nesne sınıflandırma"
        owner="oidc_"+"a"*64
        second="oidc_"+"b"*64
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"private.sqlite3"
            model_dir=Path(tmp)/"operator-model"
            model_dir.mkdir()
            c=AgentColony(path); agent=c.create_founder("Fixture","isolated")
            before=path.read_bytes()
            buf=BytesIO()
            Image.new("RGB",(2,2)).save(buf,format="PNG")
            raw=buf.getvalue()
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(path)!r})
render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get("owner",{owner!r}))
""")
            with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"required",
                      "CANO_LOCAL_VISION_ENABLED":"1","CANO_LOCAL_VISION_MODEL_DIR":str(model_dir)}), \
                 patch("core.cano_semantic_vision.classify_image",
                       return_value={"status":"matched","label":"fixture","provider_calls":0}) as classifier, \
                 patch.object(AgentColony,"run",side_effect=AssertionError("remote provider called")) as provider:
                app.run()
                self.assertIn(label,app.selectbox[0].options)
                app.selectbox[0].select(label).run()
                self.assertFalse(app.exception,app.exception)
                classifier.assert_not_called()
                app.file_uploader[0].set_value(("fixture.png",raw,"image/png"))
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error,app.error)
                self.assertEqual(json.loads(app.json[0].value)["label"],"fixture")
                classifier.assert_called_once_with(raw,model_dir=model_dir,min_score_pct=60,min_margin_pct=15)
                app.session_state["owner"]=second
                app.run()
                self.assertFalse(app.json)
                app.selectbox[0].select(label).run()
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertFalse(app.json)
                self.assertEqual(classifier.call_count,1)
                app.file_uploader[0].set_value(("large.png",b"x"*1048577,"image/png"))
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertEqual(classifier.call_count,1)
                app.session_state["owner"]="unverified-owner"
                app.run()
                self.assertNotIn(label,app.selectbox[0].options)
                app.session_state["owner"]=owner
                with patch.dict(os.environ,{"CANO_LOCAL_VISION_ENABLED":"0"}):
                    app.run()
                    self.assertNotIn(label,app.selectbox[0].options)
                with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"off"}):
                    app.run()
                    self.assertNotIn(label,app.selectbox[0].options)
                provider.assert_not_called()
            self.assertEqual(path.read_bytes(),before)
