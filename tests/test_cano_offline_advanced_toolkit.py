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
