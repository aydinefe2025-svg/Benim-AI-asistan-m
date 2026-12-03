from fractions import Fraction
import hashlib
import socket
import unittest
from unittest.mock import patch
from core.cano_measurement_compare import compare_measurements

def csv(rows): return ("id,value,unit\n"+"".join(f"{key},{v},{u}\n" for key,v,u in rows)).encode()

class CompareTest(unittest.TestCase):
    def test_order_does_not_matter_boundary_is_inclusive_and_no_provider(self):
        a=csv([("B","0.3","mm"),("A","0.1","mm")])
        b=csv([("A","0.2","mm"),("B","0.1","mm")])
        with patch.object(socket,"socket",side_effect=AssertionError("network")):
            r=compare_measurements(a,b,"0,1")
        self.assertEqual((r["status"],r["matched"],r["within"],r["outside"]),( "different",2,1,1))
        self.assertEqual(r["outliers"],[{"id":"B","delta":"0.2"}])
        self.assertEqual(r["provider_calls"],0)
        self.assertEqual(r["left_sha256"],hashlib.sha256(a).hexdigest())

    def test_reports_both_missing_lists_and_never_passes_partial_overlap(self):
        r=compare_measurements(csv([("7",0,"g"),("C",0,"g")]),csv([("7",0,"g"),("c",0,"g")]),"0")
        self.assertEqual((r["status"],r["matched"],r["only_left"],r["only_right"]),("different",1,["C"],["c"]))

    def test_rejects_duplicate_ids_mixed_units_bad_tolerance_and_formula(self):
        good=csv([("first",1,"g")])
        for bad in (csv([("first",1,"g"),("first",2,"g")]),csv([("first",1,"mg")]),csv([("first","=2","g")])):
            with self.assertRaises(ValueError): compare_measurements(good,bad,"0")
        for tol in ("-1","NaN","1,002.23",""):
            with self.assertRaises(ValueError): compare_measurements(good,good,tol)

    def test_independent_rational_oracle_120_pairs(self):
        nums=[(i*i%1379-680, i%13-6) for i in range(120)]
        def fmt(n): return ("-" if n<0 else "")+f"{abs(n)//1000}.{abs(n)%1000:03d}"
        left=csv([(f"I{i:03}",fmt(x),"mm") for i,(x,d) in enumerate(nums)])
        right=csv([(f"I{i:03}",fmt(x+d),"mm") for i,(x,d) in reversed(list(enumerate(nums)))])
        ref={f"I{i:03}":Fraction(abs(d),1000) for i,(x,d) in enumerate(nums) if abs(d)>4}
        r=compare_measurements(left,right,"0.004")
        self.assertEqual(r["matched"],120)
        self.assertEqual({x["id"]:Fraction(x["delta"]) for x in r["outliers"]},ref)
        self.assertEqual(Fraction(r["max_delta"]),Fraction(6,1000))

    def test_streamlit_explicit_compare(self):
        from importlib.util import find_spec
        if not find_spec("streamlit"): self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string("""
from core.cano_measurement_compare import render_measurement_compare
render_measurement_compare(__import__('streamlit'),owner_key='synthetic')
""").run()
        self.assertFalse(app.exception)
        app.text_area[0].set_value("id,value,unit\nA,1,mm\nB,2,mm")
        app.text_area[1].set_value("id,value,unit\nA,1,mm")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("eksik",app.warning[0].value.lower())
        app.text_area[1].set_value("id,value,unit\nA,1,mm\nB,2,mm")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Tüm kayıtlar",app.success[0].value)
