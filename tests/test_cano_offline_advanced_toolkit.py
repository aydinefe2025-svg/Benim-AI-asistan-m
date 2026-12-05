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
