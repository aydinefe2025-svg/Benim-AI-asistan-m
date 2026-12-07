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

    def test_paired_error_metrics_include_only_shared_ids_and_preserve_sign(self):
        left=csv([("A",1,"mm"),("B",4,"mm"),("left-only",999,"mm")])
        right=csv([("B",0,"mm"),("A",3,"mm"),("right-only",999,"mm")])
        with patch.object(socket,"socket",side_effect=AssertionError("network")):
            r=compare_measurements(left,right,"100")
        self.assertEqual(r["status"],"different")
        self.assertEqual(r["matched"],2)
        self.assertEqual(r.get("mean_signed_delta"),"-1")
        self.assertEqual(r.get("mean_absolute_delta"),"3")
        self.assertEqual(r.get("root_mean_square_delta"),"3.162277660168")
        self.assertEqual(r["error_decimal_places"],12)
        self.assertEqual(compare_measurements(right,left,"100")["mean_signed_delta"],"1")
        no_overlap=compare_measurements(csv([("X",0,"mm")]),csv([("Y",0,"mm")]),"0")
        for key in ("mean_signed_delta","mean_absolute_delta","root_mean_square_delta"):
            self.assertIn(key,no_overlap)
            self.assertIsNone(no_overlap[key])
        exact=compare_measurements(left,left,"0")
        self.assertEqual([exact[k] for k in ("mean_signed_delta","mean_absolute_delta","root_mean_square_delta")],["0","0","0"])

    def test_error_metrics_independent_fraction_oracle(self):
        diffs=[Fraction(i%13-6,1000) for i in range(120)]
        def fmt(n): return ("-" if n<0 else "")+f"{abs(n)//1000}.{abs(n)%1000:03d}"
        left=csv([(f"I{i:03}",fmt(i*i%1379-680),"mm") for i in range(120)])
        right=csv([(f"I{i:03}",fmt(i*i%1379-680+i%13-6),"mm") for i in reversed(range(120))])
        r=compare_measurements(left,right,"0.004")
        half=Fraction(1,2*10**12)
        self.assertLessEqual(abs(Fraction(r["mean_signed_delta"])-sum(diffs)/len(diffs)),half)
        self.assertLessEqual(abs(Fraction(r["mean_absolute_delta"])-sum(map(abs,diffs))/len(diffs)),half)
        rmse=Fraction(r["root_mean_square_delta"])
        squared=sum(d*d for d in diffs)/len(diffs)
        self.assertLessEqual(max(0,rmse-half)**2,squared)
        self.assertGreaterEqual((rmse+half)**2,squared)

    def test_saved_comparison_reproducible_from_original_files(self):
        import json
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        a=csv([("A",1,"mm"),("B",4,"mm")])
        b=csv([("A",2,"mm"),("B",4,"mm")])
        result=compare_measurements(a,b,"0")
        with TemporaryDirectory() as d:
            left,right,receipt=[Path(d)/n for n in ("left.csv","right.csv","result.json")]
            left.write_bytes(a)
            right.write_bytes(b)
            receipt.write_text(json.dumps(result),encoding="utf8")
            def run(tol="0"):
                return subprocess.run([sys.executable,"-m","core.cano_measurement_compare",
                    "--left",str(left),"--right",str(right),"--receipt",str(receipt),
                    "--tolerance",tol],capture_output=True,text=True,timeout=10)
            valid=run()
            self.assertEqual(valid.returncode,0,valid.stderr)
            self.assertEqual(json.loads(valid.stdout)["status"],"reproduced")
            self.assertEqual(json.loads(valid.stdout)["comparison_status"],"different")
            self.assertNotEqual(run("1").returncode,0)
            for changed in (dict(result,matched=True),dict(result,status="match"),
                            dict(result,outliers=[]),dict(result,provider_calls=False)):
                receipt.write_text(json.dumps(changed),encoding="utf8")
                self.assertNotEqual(run().returncode,0)
            receipt.write_text(json.dumps(result)[:-1]+',"matched":2}',encoding="utf8")
            self.assertNotEqual(run().returncode,0)
            receipt.write_text(json.dumps(result),encoding="utf8")
            right.write_bytes(b+b"\n")
            self.assertNotEqual(run().returncode,0)
            self.assertEqual(left.read_bytes(),a)
            self.assertEqual(right.read_bytes(),b+b"\n")

    def test_independent_reproduction_rejects_fault_in_primary_engine(self):
        import json
        from core import cano_measurement_compare as engine
        left=csv([("A",1,"mm"),("B",4,"mm")])
        right=csv([("A",3,"mm"),("B",0,"mm")])
        correct=engine.compare_measurements(left,right,"0")
        for key,value in (("root_mean_square_delta","3"),("mean_signed_delta","1"),
                          ("mean_absolute_delta","4"),("max_delta","2"),
                          ("outliers",[]),("status","match")):
            with self.subTest(key=key):
                faulty=dict(correct,**{key:value})
                with patch.object(engine,"compare_measurements",return_value=faulty):
                    with self.assertRaises(ValueError):
                        engine.verify_measurement_comparison(left,right,json.dumps(faulty).encode(),"0")
        with patch.object(engine,"compare_measurements",side_effect=AssertionError("primary called")):
            verified=engine.verify_measurement_comparison(left,right,json.dumps(correct).encode(),"0")
        self.assertEqual(verified["status"],"reproduced")
        self.assertEqual(verified["verification_method"],"integer_exact_v1")

    def test_independent_reproduction_extreme_and_half_even_boundaries(self):
        import json
        from core.cano_measurement_compare import verify_measurement_comparison
        cases=[
            (csv([("A",0,"mm"),("B",0,"mm")]),csv([("A","0.000000000001","mm"),("B",0,"mm")]),"0"),
            (csv([("A",0,"mm"),("B",0,"mm")]),csv([("A","-0.000000000003","mm"),("B",0,"mm")]),"0"),
            (csv([("A","999999999999999999.999999999999","mm")]),
             csv([("A","-999999999999999999.999999999999","mm")]),"0"),
            (csv([("A",1,"mm")]),csv([("B",2,"mm")]),"0"),
            (csv([("A",1,"mm")]),csv([("A",1,"mm")]),"0"),
        ]
        for a,b,tol in cases:
            receipt=json.dumps(compare_measurements(a,b,tol)).encode()
            with self.subTest(a=a,b=b):
                self.assertEqual(verify_measurement_comparison(a,b,receipt,tol)["status"],"reproduced")

    def test_verifier_reads_original_csv_without_primary_reader_or_number_parser(self):
        import json
        from core import cano_measurement_compare as engine
        left=b'\xef\xbb\xbfid;value;unit\r\n"A";"1,250";"mm"\r\nB;-0,005;mm\r\n'
        right=b'kimlik,deger,birim\nB,-0.004,mm\nA,1.251,mm\n'
        correct=engine.compare_measurements(left,right,"0,001")
        with patch.object(engine,"_read",side_effect=AssertionError("primary reader called")), patch.object(
                engine,"_number",side_effect=AssertionError("primary numeric parser called")), patch.object(
                engine.csv,"reader",side_effect=AssertionError("primary CSV reader called")):
            verified=engine.verify_measurement_comparison(left,right,json.dumps(correct).encode(),"0,001")
        self.assertEqual(verified["status"],"reproduced")
        self.assertEqual(verified["comparison_status"],"match")
        self.assertEqual(verified["verification_method"],"integer_exact_v1")

    def test_independent_reader_rejects_forged_receipt_for_bad_source(self):
        import json
        from core import cano_measurement_compare as engine
        valid=b"id,value,unit\nA,1,mm\n"
        for bad in (b"id,value,unit\nA,1,mm\nA,2,mm\n",
                    b"id,value,unit\nA,1,mm\nB,2,g\n",
                    b'id,value,unit\nA,"1,25",mm\n',
                    b'id,value,unit\nA,"1"oops,mm\n',
                    b'id,value,unit\nA,"1,mm\n',
                    b"id,value,unit\nA,1e2,mm\n",
                    b"id,value,unit\nA,1,mm\n\n"):
            forged=engine.compare_measurements(valid,valid,"0")
            forged["left_sha256"]=hashlib.sha256(bad).hexdigest()
            with self.subTest(bad=bad), patch.object(engine,"_read",return_value=({"A":__import__("decimal").Decimal(1)},"mm")):
                with self.assertRaises(ValueError):
                    engine.verify_measurement_comparison(bad,valid,json.dumps(forged).encode(),"0")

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
