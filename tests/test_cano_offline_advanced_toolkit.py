"""Deterministic acceptance cases for ten bounded CANO tools."""
import unittest
from core import cano_advanced_toolkit as m


class AdvancedToolkitTests(unittest.TestCase):
    def test_reasoning(self):
        self.assertEqual(m.solve_linear(3, 2, 7), "5/3")
        self.assertEqual(m.solve_linear(0, 2, 2), "all")
        self.assertEqual(m.solve_linear(0, 2, 3), "none")

    def test_synthesis(self):
        records=[("pressure","source-a","10"),("pressure","source-b","11")]
        self.assertEqual(m.synthesize(records), {"pressure":{"status":"conflict","values":{"10":["source-a"],"11":["source-b"]}}})
        self.assertEqual(m.synthesize([("x","a","v"),("x","a","v")]), {"x":{"status":"single_source","values":{"v":["a"]}}})

    def test_model_selection(self):
        profiles=[("fast",8,10,100,2),("accurate",9,10,200,3),("expensive",10,10,10,100)]
        self.assertEqual(m.select_model(profiles,3,80), "accurate")
        self.assertEqual(m.select_model(profiles,1,80), None)

    def test_experiment(self):
        self.assertEqual(m.simulate_cooling(100,20,50,3), ["100","60","40","30"])
        self.assertEqual(m.simulate_cooling(0,20,50,2), ["0","10","15"])

    def test_repair_diagnosis(self):
        self.assertEqual(m.diagnose({"storage":True,"network":False}), ["network"])
        self.assertEqual(m.diagnose({"storage":True}), [])

    def test_algorithm_lab(self):
        self.assertEqual(m.optimize_integer(4,-5,10), (4,0))
        self.assertEqual(m.optimize_integer(12,-5,10), (10,4))

    def test_knowledge_graph(self):
        edges=[("a","b"),("b","c"),("c","a")]
        self.assertEqual(m.knowledge_path(edges,"a","c"), ["a","b","c"])
        self.assertEqual(m.knowledge_path(edges,"a","d"), [])

    def test_resource_budget(self):
        self.assertEqual(m.plan_resources([("a",2,3),("b",2,3),("c",1,1)],3,4), [["a"],["b","c"]])
        with self.assertRaises(ValueError):
            m.plan_resources([("a",4,1)],3,4)

    def test_invention_ranking(self):
        self.assertEqual(m.rank_inventions([("a",3,4,5),("b",5,5,5)]), [("b",15),("a",12)])

    def test_failure_memory(self):
        old={"motor:timeout":1}
        self.assertEqual(m.record_failure(old,"motor","timeout"), {"motor:timeout":2})
        self.assertEqual(old,{"motor:timeout":1})

    def test_invalid_inputs(self):
        calls=[lambda:m.solve_linear(True,0,1),lambda:m.simulate_cooling(100,0,101,1),
               lambda:m.synthesize([("x","a","1"),("x","a","2")]),
               lambda:m.select_model([("a",11,10,2,1)],5,0),
               lambda:m.diagnose({"bad":1}),lambda:m.optimize_integer(0,10,1),
               lambda:m.rank_inventions([("a",6,1,1)]),lambda:m.record_failure({},"a:b","c")]
        for call in calls:
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    call()


class FailureJournalTest(unittest.TestCase):
    def test_persistence_scope_idempotence_and_conflict(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        self.assertTrue(hasattr(m,"FailureJournal"),"Durable failure journal is missing")
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"failures.sqlite3"
            a=m.FailureJournal(path,scope="owner-a")
            self.assertEqual(a.record("event-1","motor","timeout"),{"motor:timeout":1})
            b=m.FailureJournal(path,scope="owner-b")
            self.assertEqual(b.counts(),{})
            self.assertEqual(b.record("event-1","motor","timeout"),{"motor:timeout":1})
            a=m.FailureJournal(path,scope="owner-a")
            self.assertEqual(a.counts(),{"motor:timeout":1})
            self.assertEqual(a.record("event-1","motor","timeout"),{"motor:timeout":1})
            with self.assertRaises(ValueError):
                a.record("event-1","motor","different")
            self.assertEqual(a.record("event-2","motor","timeout"),{"motor:timeout":2})
            self.assertEqual(b.counts(),{"motor:timeout":1})
            with self.assertRaises(ValueError):
                a.record("event-3","bad:component","timeout")
            self.assertEqual(a.counts(),{"motor:timeout":2})

    def test_concurrent_retry_and_unrelated_database(self):
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from tempfile import TemporaryDirectory
        self.assertTrue(hasattr(m,"FailureJournal"),"Durable failure journal is missing")
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"failures.sqlite3"
            m.FailureJournal(path,scope="owner")
            def write(i):
                return m.FailureJournal(path,scope="owner").record("event-"+str(i%5),"motor","timeout")
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(write,range(20)))
            self.assertEqual(m.FailureJournal(path,scope="owner").counts(),{"motor:timeout":5})
            other=Path(tmp)/"unrelated.sqlite3"
            from contextlib import closing
            with closing(sqlite3.connect(other)) as db, db:
                db.execute("CREATE TABLE keep_me(x TEXT)")
                db.execute("INSERT INTO keep_me VALUES('untouched')")
            before=other.read_bytes()
            with self.assertRaises(ValueError):
                m.FailureJournal(other,scope="owner")
            self.assertEqual(other.read_bytes(),before)



    def test_local_journal_rejects_schema_drift_without_mutation(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            schemas=(
                "scope TEXT NOT NULL,event_id TEXT NOT NULL,component TEXT NOT NULL,reason TEXT NOT NULL",
                "scope TEXT NOT NULL,event_id TEXT NOT NULL,component TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(event_id,scope)",
                "scope TEXT NOT NULL,event_id TEXT NOT NULL,component TEXT NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(scope,event_id),UNIQUE(component)",
            )
            for i,schema in enumerate(schemas):
                path=root/("drift-"+str(i)+".sqlite3")
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("CREATE TABLE failure_events("+schema+")")
                    db.execute("PRAGMA application_id=1128353350")
                    db.execute("PRAGMA user_version=1")
                before=path.read_bytes()
                with self.subTest(schema=i):
                    with self.assertRaises(ValueError):
                        m.FailureJournal(path,scope="owner")
                    self.assertEqual(path.read_bytes(),before)
            good=root/"good.sqlite3"
            journal=m.FailureJournal(good,scope="owner")
            self.assertEqual(journal.record("event-1","motor","timeout"),{"motor:timeout":1})
            self.assertEqual(m.FailureJournal(good,scope="owner").counts(),{"motor:timeout":1})

    def test_cli_separate_process_persistence(self):
        import json
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"journal.sqlite3"
            def invoke(scope,*args):
                return subprocess.run([sys.executable,"-m","core.cano_advanced_toolkit",
                    "--journal",str(path),"--scope",scope,*args],
                    capture_output=True,text=True,timeout=15)
            for scope,args,expected in [
                ("a",("record","e1","motor","timeout"),{"motor:timeout":1}),
                ("a",("record","e1","motor","timeout"),{"motor:timeout":1}),
                ("b",("show",),{}),
                ("a",("record","e2","motor","timeout"),{"motor:timeout":2}),
                ("a",("show",),{"motor:timeout":2})]:
                result=invoke(scope,*args)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(json.loads(result.stdout),expected)
            rejected=invoke("a","record","e1","motor","different")
            self.assertEqual(rejected.returncode,2)
            self.assertFalse(rejected.stdout)
            self.assertEqual(json.loads(invoke("a","show").stdout),{"motor:timeout":2})


class ScientificToolkitTest(unittest.TestCase):
    def test_exact_coupled_linear_system(self):
        self.assertTrue(hasattr(m,"solve_linear_system"),"Coupled equation solver missing")
        self.assertEqual(m.solve_linear_system([[2,1],[1,-1]],[7,2]),
                         {"status":"unique","solution":["3","1"]})
        self.assertEqual(m.solve_linear_system([[0,2],[3,1]],[1,1]),
                         {"status":"unique","solution":["1/6","1/2"]})
        self.assertEqual(m.solve_linear_system([[1,2],[2,4]],[3,6]),
                         {"status":"infinite","solution":None})
        self.assertEqual(m.solve_linear_system([[1,2],[2,4]],[3,7]),
                         {"status":"inconsistent","solution":None})
        with self.assertRaises(ValueError):
            m.solve_linear_system([[True]],[1])
        with self.assertRaises(ValueError):
            m.solve_linear_system([[1,2]],[1])

    def test_heat_equation_analytic_convergence_and_stability(self):
        import math
        self.assertTrue(hasattr(m,"simulate_heat_1d"),"Spatial heat solver missing")
        coarse=m.simulate_heat_1d(20,100,100,100)
        fine=m.simulate_heat_1d(40,400,100,100)
        self.assertEqual(len(coarse["temperature"]),21)
        self.assertEqual(len(fine["temperature"]),41)
        self.assertEqual(fine["temperature"][0],0)
        self.assertEqual(fine["temperature"][-1],0)
        exact=math.exp(-math.pi**2*.1*.1)
        self.assertLess(abs(fine["temperature"][20]-exact),0.0001)
        self.assertGreater(coarse["max_abs_error"],3.8*fine["max_abs_error"])
        self.assertLess(fine["max_abs_error"],0.0001)
        self.assertTrue(all(0 <= v <= 1 for v in fine["temperature"]))
        self.assertAlmostEqual(fine["temperature"][20],exact,places=4)
        with self.assertRaises(ValueError):
            m.simulate_heat_1d(100,1,1000,1000)
        with self.assertRaises(ValueError):
            m.simulate_heat_1d(True,100,100,100)


class ResourceOptimizationTest(unittest.TestCase):
    def test_exact_budget_against_independent_enumeration(self):
        import itertools
        import random
        self.assertTrue(hasattr(m,"optimize_portfolio"),"Exact budget optimizer missing")
        rng=random.Random(1226)
        for trial in range(100):
            rows=[("item-"+str(i),rng.randint(1,10),rng.randint(0,20))
                  for i in range(rng.randint(0,9))]
            budget=rng.randint(0,25)
            feasible=[]
            for mask in itertools.product((False,True),repeat=len(rows)):
                chosen=[row for row,flag in zip(rows,mask) if flag]
                cost=sum(row[1] for row in chosen)
                value=sum(row[2] for row in chosen)
                if cost<=budget:
                    feasible.append((-value,cost,tuple(sorted(row[0] for row in chosen))))
            expected=min(feasible)
            actual=m.optimize_portfolio(rows,budget)
            self.assertEqual((-actual["value"],actual["cost"],tuple(actual["selected"])),expected)
            self.assertEqual(actual,m.optimize_portfolio(list(reversed(rows)),budget))
        self.assertEqual(m.optimize_portfolio([("a",6,9),("b",5,8),("c",5,8)],10),
                         {"selected":["b","c"],"cost":10,"value":16})

    def test_budget_invalid_inputs(self):
        self.assertTrue(hasattr(m,"optimize_portfolio"),"Exact budget optimizer missing")
        for rows,budget in [
                ([("a",0,1)],1),([("a",1,-1)],1),
                ([("a",1,2),("a",1,3)],2),([("a",True,1)],1),
                ([],True),([],20001),([("x"+str(i),1,1) for i in range(101)],1)]:
            with self.subTest(rows=len(rows),budget=budget):
                with self.assertRaises(ValueError):
                    m.optimize_portfolio(rows,budget)


class EvidenceReasoningV1Tests(unittest.TestCase):
    def test_evidence_intervals_preserve_provenance_and_conflicts(self):
        self.assertTrue(hasattr(m,"audit_evidence_intervals"),"Evidence interval audit missing")
        rows=[["pressure","s1","Pa",9,11],["pressure","s2","Pa",10,12],
              ["pressure","s1","Pa",9,11],["temperature","s3","K",1,2],
              ["temperature","s4","K",4,5]]
        actual=m.audit_evidence_intervals(rows)
        self.assertEqual(actual, {
            "pressure":{"unit":"Pa","status":"compatible","intersection":[10,11],
                        "sources":[["s1",9,11],["s2",10,12]]},
            "temperature":{"unit":"K","status":"disjoint","intersection":None,
                           "sources":[["s3",1,2],["s4",4,5]]}})
        self.assertEqual(m.audit_evidence_intervals(list(reversed(rows))),actual)
        self.assertEqual(m.audit_evidence_intervals([["x","a","mm",0,0]])["x"]["status"],"single_source")
        for invalid in ([["x","a","mm",2,1]],
                        [["x","a","mm",0,1],["x","b","cm",0,1]],
                        [["x","a","mm",0,1],["x","a","mm",0,2]],
                        [["x","a","mm",True,1]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                m.audit_evidence_intervals(invalid)

    def test_interval_difference_is_conservative_not_probability(self):
        self.assertTrue(hasattr(m,"interval_difference"),"Interval uncertainty motor missing")
        self.assertEqual(m.interval_difference([10,12],[3,5]),
                         {"difference":[5,9],"relation":"above"})
        self.assertEqual(m.interval_difference([3,5],[10,12]),
                         {"difference":[-9,-5],"relation":"below"})
        self.assertEqual(m.interval_difference([1,3],[3,4]),
                         {"difference":[-3,0],"relation":"overlap"})
        for invalid in ([2,1],[True,2],[0],[float("inf"),2]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                m.interval_difference(invalid,[0,1])

    def test_hypothesis_path_returns_sources_and_rejects_cycles(self):
        self.assertTrue(hasattr(m,"causal_hypothesis_path"),"Provenance hypothesis graph missing")
        edges=[["heat","stress","s2"],["heat","stress","s1"],
               ["heat","stress","s1"],["stress","crack","s3"]]
        expected={"status":"hypothesis_path","causation_verified":False,
                  "path":["heat","stress","crack"],
                  "links":[["heat","stress",["s1","s2"]],["stress","crack",["s3"]]]}
        self.assertEqual(m.causal_hypothesis_path(edges,"heat","crack"),expected)
        self.assertEqual(m.causal_hypothesis_path(list(reversed(edges)),"heat","crack"),expected)
        self.assertEqual(m.causal_hypothesis_path(edges,"crack","heat")["path"],[])
        for invalid in (edges+[["crack","heat","s4"]],edges+[["z","z","s5"]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                m.causal_hypothesis_path(invalid,"heat","crack")

    def test_pareto_front_excludes_dominated_and_over_budget(self):
        self.assertTrue(hasattr(m,"pareto_front"),"Multi-objective optimizer missing")
        rows=[["a",3,9,4],["b",5,11,2],["c",4,8,5],
              ["d",3,9,4],["e",9,20,0],["f",1,2,9]]
        expected=["a","b","d"]
        self.assertEqual(m.pareto_front(rows,6,5),expected)
        self.assertEqual(m.pareto_front(list(reversed(rows)),6,5),expected)
        self.assertEqual(m.pareto_front(rows,0,0),[])
        for invalid in ([["a",1,2,3],["a",2,3,4]],[["a",-1,2,3]],
                        [["a",1,2,True]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                m.pareto_front(invalid,6,5)


class ExperimentTwinResourceV1Tests(unittest.TestCase):
    def test_factorial_plan_balanced_reproducible_and_bounded(self):
        from itertools import product
        self.assertTrue(hasattr(m,"design_factorial_experiment"),"Factorial experiment designer missing")
        factors=[["temp",20,40],["speed",1,3]]
        actual=m.design_factorial_experiment(factors,3,42)
        self.assertEqual(len(actual),12)
        self.assertEqual([r["run"] for r in actual],list(range(1,13)))
        for block in range(1,4):
            rows=[r for r in actual if r["block"]==block]
            self.assertEqual(len(rows),4)
            self.assertEqual({(r["levels"]["temp"],r["levels"]["speed"]) for r in rows},
                             set(product((20,40),(1,3))))
        self.assertEqual(actual,m.design_factorial_experiment(list(reversed(factors)),3,42))
        self.assertEqual(actual,m.design_factorial_experiment(factors,3,42))
        for bad,repeats,seed in [([],1,1),([["x",1,1]],1,1),([["x",2,1]],1,1),
                                  ([["x",1,2],["x",3,4]],1,1), (factors,0,1),
                                  (factors,11,1),(factors,1,True),
                                  ([[str(i),0,1] for i in range(7)],1,1)]:
            with self.subTest(bad=bad,repeats=repeats,seed=seed),self.assertRaises(ValueError):
                m.design_factorial_experiment(bad,repeats,seed)

    def test_affine_calibration_uses_disjoint_holdout_and_exact_errors(self):
        self.assertTrue(hasattr(m,"validate_affine_twin"),"Affine holdout validation missing")
        train=[["a",0,1],["b",1,3],["c",2,5]]
        holdout=[["d",3,7],["e",4,10]]
        expected={"slope":"2","intercept":"1","mae":"1/2","max_abs_error":"1",
                  "within_tolerance":True,
                  "holdout":[["d","7","0"],["e","9","1"]]}
        self.assertEqual(m.validate_affine_twin(train,holdout,1),expected)
        self.assertEqual(m.validate_affine_twin(list(reversed(train)),list(reversed(holdout)),1),expected)
        self.assertFalse(m.validate_affine_twin(train,holdout,0)["within_tolerance"])
        for tr,ho,tol in [([["a",0,1],["b",0,2]],holdout,1),
                          (train,[["a",3,7],["e",4,10]],1),
                          (train,[["d",2,5],["e",4,10]],1),
                          (train,[["d",3,7],["d",4,10]],1),
                          (train,[["d",3,7]],1),(train,holdout,True)]:
            with self.subTest(tr=tr,ho=ho,tol=tol),self.assertRaises(ValueError):
                m.validate_affine_twin(tr,ho,tol)

    def test_dependency_resource_plan_respects_all_limits(self):
        self.assertTrue(hasattr(m,"plan_dependency_resources"),"Dependency resource planner missing")
        rows=[["A",4,2,2,0],["B",3,1,2,1],["C",2,2,1,1],["D",1,1,1,0]]
        deps=[["A","C"],["B","D"]]
        expected={"estimated_duration":6,"batches":[
            {"jobs":["A","B"],"duration":4,"cpu":3,"memory":4,"gpu":1},
            {"jobs":["C","D"],"duration":2,"cpu":3,"memory":2,"gpu":1}]}
        self.assertEqual(m.plan_dependency_resources(rows,deps,3,4,1),expected)
        self.assertEqual(m.plan_dependency_resources(list(reversed(rows)),list(reversed(deps)),3,4,1),expected)
        self.assertEqual(m.plan_dependency_resources([],[],3,4,0),{"estimated_duration":0,"batches":[]})
        for rs,ds,cpu,ram,gpu in [(rows,deps+[["C","A"]],3,4,1),
                                  (rows,[["unknown","A"]],3,4,1),
                                  (rows,deps,1,4,1),(rows,deps,3,4,0),
                                  (rows+[rows[0]],deps,3,4,1),
                                  (rows,[["A","A"]],3,4,1)]:
            with self.subTest(rs=rs,ds=ds,cpu=cpu,ram=ram,gpu=gpu),self.assertRaises(ValueError):
                m.plan_dependency_resources(rs,ds,cpu,ram,gpu)


class KnowledgeModelVisionV1Tests(unittest.TestCase):
    def test_paired_model_ranking_requires_complete_repeated_case_matrix(self):
        self.assertTrue(hasattr(m,"compare_model_measurements"),"Matched model comparison missing")
        cases=["c1","c2"]
        rows=[["A","c1",1,True,10,2],["A","c1",2,True,12,2],
              ["A","c2",1,True,10,2],["A","c2",2,False,12,2],
              ["B","c1",1,True,20,1],["B","c1",2,True,20,1],
              ["B","c2",1,True,20,1],["B","c2",2,True,20,1]]
        expected={"ranked":["B","A"],"models":{
            "A":{"both_passed":1,"total_cases":2,"total_cost":8,"mean_latency_ms":"11","eligible":True},
            "B":{"both_passed":2,"total_cases":2,"total_cost":4,"mean_latency_ms":"20","eligible":True}},
            "actual_calls":0,"measurements_verified":False}
        self.assertEqual(m.compare_model_measurements(cases,rows,8,50),expected)
        self.assertEqual(m.compare_model_measurements(cases[::-1],rows[::-1],8,50),expected)
        self.assertEqual(m.compare_model_measurements(cases,rows,7,50)["ranked"],["B"])
        self.assertEqual(m.compare_model_measurements(cases,rows,8,100)["ranked"],["B"])
        for bad in (rows[:-1],rows+[rows[0]],rows+[["A","c3",1,True,1,1]],
                    rows[:-1]+[["B","c2",2,1,20,1]]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                m.compare_model_measurements(cases,bad,8,50)
        with self.assertRaises(ValueError):
            m.compare_model_measurements(["c1","c1"],rows,8,50)

    def test_png_pixel_analysis_is_actual_decoding_not_semantic_recognition(self):
        self.assertTrue(hasattr(m,"analyze_small_image"),"Image pixel analyzer missing")
        import base64
        from io import BytesIO
        from PIL import Image
        def encode(image,fmt="PNG",**kw):
            buf=BytesIO()
            image.save(buf,format=fmt,**kw)
            return base64.b64encode(buf.getvalue()).decode("ascii")
        image=Image.new("L",(2,2))
        image.putdata([0,64,128,255])
        out=m.analyze_small_image(encode(image))
        self.assertEqual((out["format"],out["width"],out["height"]),("PNG",2,2))
        self.assertEqual(out["mean_luma"],"447/4")
        self.assertEqual(out["min_luma"],0)
        self.assertEqual(out["max_luma"],255)
        self.assertEqual(sum(out["histogram"]),4)
        self.assertEqual([out["histogram"][i] for i in (0,64,128,255)],[1,1,1,1])
        self.assertFalse(out["semantic_recognition"])
        self.assertEqual(out["provider_calls"],0)
        rgb=Image.new("RGB",(1,1),(100,100,100))
        self.assertEqual(m.analyze_small_image(encode(rgb,"JPEG"))["mean_luma"],"100")
        for payload in ("not base64!",encode(Image.new("RGBA",(1,1))),
                        encode(Image.new("L",(513,1))),encode(rgb,"BMP"),
                        encode(image,save_all=True,append_images=[image.copy()])):
            with self.subTest(payload=payload[:16]),self.assertRaises(ValueError):
                m.analyze_small_image(payload)


class HeatFieldV1Tests(unittest.TestCase):
    def test_insulated_heat_field_conserves_heat_and_matches_hand_calculation(self):
        self.assertTrue(hasattr(m,"simulate_heat_field_2d"),"2D heat field solver missing")
        # One 0.1-second step, alpha=1 mm²/s, square 1 mm cells.
        out=m.simulate_heat_field_2d([[100,0],[0,0]],1,1,1000,100,1)
        self.assertEqual(out["temperature"],[[80.0,10.0],[10.0,0.0]])
        self.assertAlmostEqual(out["initial_mean"],25)
        self.assertAlmostEqual(out["final_mean"],25)
        self.assertLess(out["conservation_error"],1e-10)
        self.assertAlmostEqual(out["stability_sum"],0.2)
        self.assertEqual(out["boundary"],"insulated")
        uniform=m.simulate_heat_field_2d([[25,25,25],[25,25,25]],1,2,1000,1000,20)
        self.assertEqual(uniform["temperature"],[[25.0]*3,[25.0]*3])
        # Rectangular cells have distinct diffusion weights.
        anis=m.simulate_heat_field_2d([[100,0],[0,0]],1,2,1000,100,1)
        self.assertEqual(anis["temperature"],[[87.5,10.0],[2.5,0.0]])

    def test_heat_field_analytic_cosine_mode_and_convergence(self):
        import math
        self.assertTrue(hasattr(m,"simulate_heat_field_2d"),"2D heat field solver missing")
        errors=[]
        # Insulated length 16 mm, initial cosine mode, alpha=1 mm²/s.
        # Integer-rounded input at each cell centre; exact continuous decay.
        for n,dx in ((8,2),(16,1)):
            initial=[round(1000+1000*math.cos(math.pi*(i+0.5)/n)) for i in range(n)]
            out=m.simulate_heat_field_2d([initial,initial],dx,dx,1000,10000,1000)
            expected=[1000+1000*math.exp(-math.pi**2*10/16**2)*math.cos(math.pi*(i+0.5)/n)
                      for i in range(n)]
            error=max(abs(a-b) for a,b in zip(out["temperature"][0],expected))
            errors.append(error)
            self.assertLess(out["conservation_error"],1e-8)
            self.assertGreaterEqual(min(map(min,out["temperature"])),min(initial)-1e-8)
            self.assertLessEqual(max(map(max,out["temperature"])),max(initial)+1e-8)
        self.assertLess(errors[0],5)
        self.assertLess(errors[1],2)
        self.assertLess(errors[1],errors[0])

    def test_heat_field_rejects_unstable_and_excessive_work(self):
        self.assertTrue(hasattr(m,"simulate_heat_field_2d"),"2D heat field solver missing")
        for args in (([[0,1],[1,0]],1,1,1000,1000,1),
                     ([[0,1],[1]],1,1,1000,100,1),
                     ([[0,True],[1,0]],1,1,1000,100,1),
                     ([[0,1],[1,0]],0,1,1000,100,1),
                     ([[0,1],[1,0]],1,1,1000,100,0),
                     ([[0]*64 for _ in range(64)],1,1,1,1,10000)):
            with self.subTest(shape=len(args[0])),self.assertRaises(ValueError):
                m.simulate_heat_field_2d(*args)


class GeometryVisionV1Tests(unittest.TestCase):
    @staticmethod
    def encode(rows):
        from io import BytesIO
        from PIL import Image
        im=Image.new("L",(len(rows[0]),len(rows)))
        im.putdata([v for row in rows for v in row])
        buf=BytesIO()
        im.save(buf,format="PNG")
        return buf.getvalue()

    def test_detect_distinct_regions_and_measure_geometry(self):
        self.assertTrue(hasattr(m,"analyze_image_geometry"),"Geometric region analyzer missing")
        raw=self.encode([[255,255,0,0,255],[255,255,0,0,255],
                         [0,0,0,0,0],[0,255,255,255,0],
                         [0,255,0,255,0]])
        result=m.analyze_image_geometry(raw,128,"bright",1)
        self.assertEqual(result["foreground_pixels"],11)
        self.assertEqual(result["region_count"],3)
        self.assertEqual(result["regions"],[
            {"area_px":4,"bbox":[0,0,2,2],"perimeter_px":8,"shape":"square"},
            {"area_px":2,"bbox":[4,0,5,2],"perimeter_px":6,"shape":"rectangle"},
            {"area_px":5,"bbox":[1,3,4,5],"perimeter_px":12,"shape":"irregular"}])
        self.assertFalse(result["semantic_recognition"])
        self.assertEqual(result["provider_calls"],0)
        filtered=m.analyze_image_geometry(raw,128,"bright",3)
        self.assertEqual(filtered["region_count"],2)
        self.assertEqual(filtered["discarded_pixels"],2)

    def test_diagonal_contact_and_dark_polarity(self):
        self.assertTrue(hasattr(m,"analyze_image_geometry"),"Geometric region analyzer missing")
        raw=self.encode([[0,255],[255,0]])
        out=m.analyze_image_geometry(raw,128,"dark",1)
        self.assertEqual(out["region_count"],2)
        self.assertEqual([r["area_px"] for r in out["regions"]],[1,1])
        self.assertEqual([r["perimeter_px"] for r in out["regions"]],[4,4])
        empty=m.analyze_image_geometry(self.encode([[0,0],[0,0]]),128,"bright",1)
        self.assertEqual(empty["regions"],[])
        self.assertEqual(empty["foreground_pixels"],0)
        for args in ((raw,True,"bright",1),(raw,256,"bright",1),
                     (raw,128,"unknown",1),(raw,128,"bright",0),
                     (b"invalid",128,"bright",1)):
            with self.subTest(args=args[1:]),self.assertRaises(ValueError):
                m.analyze_image_geometry(*args)


class TemplateVisionTests(unittest.TestCase):
    def test_translation_scale_and_unknown(self):
        self.assertTrue(hasattr(m,"recognize_image_template"),"Template recognizer missing")
        encode=GeometryVisionV1Tests.encode
        l=encode([[255,0],[255,255]])
        corner=encode([[255,255],[0,255]])
        enlarged=encode([[0,0,0,0,0,0],[0,255,255,0,0,0],
                         [0,255,255,0,0,0],[0,255,255,255,255,0],
                         [0,255,255,255,255,0],[0,0,0,0,0,0]])
        out=m.recognize_image_template(enlarged,[("L",l),("corner",corner)],128,"bright",5,5)
        self.assertEqual(out["status"],"matched")
        self.assertEqual(out["label"],"L")
        self.assertEqual(out["distances"][0],["L","0"])
        self.assertFalse(out["semantic_recognition"])
        self.assertEqual(out["provider_calls"],0)
        unknown=m.recognize_image_template(encode([[255,255],[255,255]]),
                                            [("L",l),("corner",corner)],128,"bright",5,5)
        self.assertEqual(unknown["status"],"unknown")
        self.assertIsNone(unknown["label"])

    def test_ambiguous_empty_and_invalid_templates(self):
        self.assertTrue(hasattr(m,"recognize_image_template"),"Template recognizer missing")
        encode=GeometryVisionV1Tests.encode
        a=encode([[255,0],[255,255]])
        blank=encode([[0,0],[0,0]])
        out=m.recognize_image_template(a,[("A",a),("B",a)],128,"bright",5,1)
        self.assertEqual(out["status"],"ambiguous")
        self.assertIsNone(out["label"])
        for args in ((blank,[("A",a)],128,"bright",5,1),
                     (a,[("A",blank)],128,"bright",5,1),
                     (a,[("A",a),("A",a)],128,"bright",5,1),
                     (a,[("A",a)]*17,128,"bright",5,1),
                     (a,[("A",a)],128,"bright",True,1),
                     (a,[("A",a)],128,"bright",5,0)):
            with self.subTest(args=args[2:]),self.assertRaises(ValueError):
                m.recognize_image_template(*args)
        black=encode([[0,255],[0,0]])
        self.assertEqual(m.recognize_image_template(black,[("A",black)],128,"dark",0,1)["label"],"A")


class HypothesisAuditV1Tests(unittest.TestCase):
    def test_falsification_and_discriminating_measurement(self):
        self.assertTrue(hasattr(m,"audit_hypotheses"),"Hypothesis audit missing")
        obs=[["x","s1","Pa",10,12],["x","s2","Pa",11,13]]
        preds=[["A","x","Pa",10,12],["A","y","Pa",1,3],
               ["B","x","Pa",0,5],["B","y","Pa",1,3],
               ["C","x","Pa",11,15],["C","y","Pa",7,9]]
        r=m.audit_hypotheses(obs,preds)
        self.assertEqual(r["hypotheses"],{
            "A":{"status":"incomplete","overlap":["x"],"contradicted":[],"unresolved":["y"]},
            "B":{"status":"contradicted","overlap":[],"contradicted":["x"],"unresolved":["y"]},
            "C":{"status":"incomplete","overlap":["x"],"contradicted":[],"unresolved":["y"]}})
        self.assertEqual(r["discriminating_tests"],[{"case":"y","unit":"Pa","pairs":[["A","C"]]}])
        self.assertFalse(r["independently_verified"])
        self.assertEqual(r,m.audit_hypotheses(obs[::-1],preds[::-1]))
        final=m.audit_hypotheses(obs+[["y","s3","Pa",8,8]],preds)
        self.assertEqual(final["hypotheses"]["C"]["status"],"not_refuted")
        self.assertEqual(final["hypotheses"]["A"]["status"],"contradicted")
        self.assertEqual(final["discriminating_tests"],[])

    def test_conflicting_evidence_missing_predictions_and_units(self):
        self.assertTrue(hasattr(m,"audit_hypotheses"),"Hypothesis audit missing")
        obs=[["x","s1","mm",0,1],["x","s2","mm",4,5],["z","s3","mm",1,2]]
        preds=[["A","x","mm",10,11],["B","x","mm",2,3]]
        out=m.audit_hypotheses(obs,preds)
        self.assertEqual(out["conflicting_cases"],["x"])
        self.assertEqual(out["hypotheses"]["A"],{
            "status":"incomplete","overlap":[],"contradicted":[],"unresolved":["x","z"]})
        self.assertEqual(out["discriminating_tests"],[])
        for bad in ([],preds+[preds[0]],preds+[["C","x","cm",1,2]],
                    preds+[["C","y","mm",3,1]],preds+[["C","y","mm",True,1]]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                m.audit_hypotheses(obs,bad)
        self.assertEqual(m.audit_hypotheses([],[
            ["A","y","mm",0,2],["B","y","mm",2,4]])["discriminating_tests"],[])


class CompositeHeatV1Tests(unittest.TestCase):
    def test_interface_harmonic_flux_and_energy_balance(self):
        self.assertTrue(hasattr(m,"simulate_composite_heat_2d"),"Composite heat solver missing")
        # 1 and 3 W/(m K): harmonic interface k=1.5.
        # Volumetric heat capacity differs by factor two.
        initial=[[100,0],[100,0]]
        k=[[1000,3000],[1000,3000]]
        cv=[[1000,2000],[1000,2000]]
        r=m.simulate_composite_heat_2d(initial,k,cv,10,10,10,1)
        self.assertEqual(r["temperature"],[[85.0,7.5],[85.0,7.5]])
        self.assertAlmostEqual(r["initial_energy_j_per_m"],20.0)
        self.assertAlmostEqual(r["final_energy_j_per_m"],20.0)
        self.assertLess(r["energy_error_j_per_m"],1e-10)
        self.assertEqual(r["boundary"],"insulated")
        self.assertAlmostEqual(r["max_stability_weight"],0.25)
        self.assertEqual(initial,[[100,0],[100,0]])

    def test_composite_analytic_two_cell_equilibrium_and_uniform_limit(self):
        import math
        self.assertTrue(hasattr(m,"simulate_composite_heat_2d"),"Composite heat solver missing")
        initial=[[100,0],[100,0]]
        k=[[1000,3000],[1000,3000]]
        cv=[[1000,2000],[1000,2000]]
        # Exact two-control-volume transient: temperature difference decays
        # with rate g(1/C1+1/C2)=22.5 /s; equilibrium is 100/3.
        exact_delta=100*math.exp(-22.5*0.1)
        errors=[]
        for steps in (100,400):
            r=m.simulate_composite_heat_2d(initial,k,cv,10,10,100,steps)
            left,right=r["temperature"][0]
            errors.append(abs((left-right)-exact_delta))
            self.assertAlmostEqual(left+2*right,100,places=10)
            self.assertLess(r["energy_error_j_per_m"],1e-9)
        self.assertLess(errors[1],errors[0])
        self.assertLess(errors[1],0.1)
        homogeneous=m.simulate_composite_heat_2d(
            [[100,0],[0,0]],[[1000,1000],[1000,1000]],
            [[1000000,1000000],[1000000,1000000]],1,1,100,1)
        self.assertEqual(homogeneous["temperature"],
                         m.simulate_heat_field_2d([[100,0],[0,0]],1,1,1000,100,1)["temperature"])

    def test_composite_heat_rejects_invalid_properties_and_unstable_step(self):
        self.assertTrue(hasattr(m,"simulate_composite_heat_2d"),"Composite heat solver missing")
        initial=[[100,0],[100,0]]
        k=[[1000,3000],[1000,3000]]
        cv=[[1000,2000],[1000,2000]]
        for args in ((initial,k,cv,10,10,1000,1),
                     (initial,[[0,3000],[1000,3000]],cv,10,10,10,1),
                     (initial,k,[[1000,True],[1000,2000]],10,10,10,1),
                     (initial,[[1000]],cv,10,10,10,1),
                     (initial,k,cv,0,10,10,1),
                     (initial,k,cv,10,10,10,0)):
            with self.subTest(args=args[3:]),self.assertRaises(ValueError):
                m.simulate_composite_heat_2d(*args)


class CompositeHeatBoundaryTests(unittest.TestCase):
    def test_uniform_internal_heating_and_signed_energy_balance(self):
        grid=[[20,20],[20,20]]
        k=[[1000,1000],[1000,1000]]
        cv=[[1000,1000],[1000,1000]]
        q=[[2000,2000],[2000,2000]]
        r=m.simulate_composite_heat_2d(grid,k,cv,10,10,1000,100,q,0,20)
        for row in r["temperature"]:
            for t in row:
                self.assertAlmostEqual(t,22.0,places=10)
        self.assertAlmostEqual(r["source_energy_j_per_m"],0.8,places=10)
        self.assertAlmostEqual(r["boundary_energy_j_per_m"],0.0,places=10)
        self.assertLess(r["energy_error_j_per_m"],1e-9)

    def test_convective_cooling_analytic_and_unstable_rejection(self):
        import math
        grid=[[100,100],[100,100]]
        k=[[1,1],[1,1]]
        cv=[[1000,1000],[1000,1000]]
        q=[[0,0],[0,0]]
        r=m.simulate_composite_heat_2d(grid,k,cv,10,10,1000,1000,q,1000,20)
        exact=20+80*math.exp(-0.2)
        self.assertAlmostEqual(r["temperature"][0][0],exact,delta=0.002)
        self.assertLess(r["boundary_energy_j_per_m"],0)
        self.assertLess(r["energy_error_j_per_m"],1e-8)
        with self.assertRaises(ValueError):
            m.simulate_composite_heat_2d(grid,k,cv,10,10,1000,1,q,1000000,20)
        with self.assertRaises(ValueError):
            m.simulate_composite_heat_2d(grid,k,cv,10,10,1000,100,[[1]],0,20)



class StructuredReasoningTests(unittest.TestCase):
    def test_order_neighbors_and_boundaries(self):
        self.assertTrue(hasattr(m,"sequence_neighbor"),"Sequence reasoning missing")
        self.assertEqual(m.sequence_neighbor(["kes","ölç","birleştir"],"birleştir","before"),
                         {"status":"resolved","answer":"ölç"})
        self.assertEqual(m.sequence_neighbor(["wash","dry","pack"],"wash","after"),
                         {"status":"resolved","answer":"dry"})
        self.assertEqual(m.sequence_neighbor(["a","b"],"a","before"),
                         {"status":"boundary","answer":None})
        self.assertEqual(m.sequence_neighbor(["a","b"],"z","after"),
                         {"status":"unknown","answer":None})
        for args in ((["a","a"],"a","after"),([],"a","after"),
                     (["a","b"],"a","invalid"),(["a",1],"a","after")):
            with self.subTest(args=args),self.assertRaises(ValueError):
                m.sequence_neighbor(*args)

    def test_conditional_decision_resolves_conflict_and_missing_facts(self):
        self.assertTrue(hasattr(m,"resolve_structured_decision"),"Conditional reasoning missing")
        rules=[["dur","temperature",">",80],["çalış","temperature","<=",80]]
        self.assertEqual(m.resolve_structured_decision({"temperature":92},rules),
                         {"status":"resolved","answer":"dur","matched":["dur"],"unresolved":[]})
        self.assertEqual(m.resolve_structured_decision({"temperature":80},rules)["answer"],"çalış")
        self.assertEqual(m.resolve_structured_decision({},rules)["status"],"incomplete")
        self.assertEqual(m.resolve_structured_decision({"temperature":92},rules+[["uyar","temperature",">",90]])["status"],"ambiguous")
        self.assertEqual(m.resolve_structured_decision({"temperature":92},rules+[["uyar","pressure",">",3]])["status"],"incomplete")
        self.assertEqual(m.resolve_structured_decision({"temperature":80},[rules[0]])["status"],"no_match")
        self.assertEqual(m.resolve_structured_decision({"sensor":"broken"},[["stop","sensor","==","broken"]])["answer"],"stop")
        for facts,bad in (({"temperature":True},rules),({"temperature":92},[["dur","temperature","exec",80]]),
                          ({"temperature":92},[["dur","temperature",">","80"]]),
                          ({"temperature":92},[["dur","temperature",">",80],["dur","temperature",">",80]])):
            with self.subTest(facts=facts,bad=bad),self.assertRaises(ValueError):
                m.resolve_structured_decision(facts,bad)


class TaskReadinessTests(unittest.TestCase):
    def test_dependency_failure_review_deadline_and_priority(self):
        self.assertTrue(hasattr(m,"assess_task_readiness"),"Task readiness engine missing")
        tasks=[["a","accepted",0,0],["b","review_pending",3,0],
               ["c","pending",80,0],["d","failed",0,0],
               ["e","pending",99,0],["f","pending",99,0],
               ["g","pending",5,10],["h","pending",99,0],
               ["i","pending",10,40],["j","pending",10,30],
               ["k","pending",20,0],["l","running",1,0]]
        edges=[["a","b"],["b","c"],["d","e"],["e","f"],["g","h"],["a","i"]]
        result=m.assess_task_readiness(tasks,edges,10)
        self.assertEqual(result["ready"],["k","j","i"])
        self.assertEqual(result["waiting"],{"c":["b"]})
        self.assertEqual(result["blocked"],{"e":["d"],"f":["d"],"h":["g"]})
        self.assertEqual(result["expired"],["g"])
        self.assertEqual(result["running"],["l"])
        self.assertEqual(result["review_pending"],["b"])
        self.assertEqual(result["accepted"],["a"])
        self.assertEqual(result["failed"],["d"])
        self.assertEqual(result["provider_calls"],0)
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result,m.assess_task_readiness(list(reversed(tasks)),list(reversed(edges)),10))

    def test_invalid_graph_and_inconsistent_execution_state_rejected(self):
        self.assertTrue(hasattr(m,"assess_task_readiness"),"Task readiness engine missing")
        tasks=[["a","pending",1,0],["b","pending",1,0]]
        for rows,edges,now in (
                (tasks,[["a","b"],["b","a"]],0),
                (tasks,[["missing","b"]],0),
                (tasks,[["a","b"],["a","b"]],0),
                (tasks,[["a","a"]],0),
                (tasks+tasks[:1],[],0),
                ([["a","running",1,0],["b","pending",1,0]],[["b","a"]],0),
                ([["a","accepted",1,0],["b","review_pending",1,0]],[["b","a"]],0),
                ([["a","pending",True,0]],[],0),
                ([["a","pending",1,-1]],[],0),
                (tasks,[],True)):
            with self.subTest(rows=rows,edges=edges,now=now),self.assertRaises(ValueError):
                m.assess_task_readiness(rows,edges,now)
