from decimal import Decimal
from fractions import Fraction
import hashlib
import socket
import unittest
from unittest.mock import patch
from core.cano_measurement_csv import summarize_measurements

class MeasurementTest(unittest.TestCase):
    def test_exact_decimal_and_source_no_network(self):
        raw=b"value,unit\n0.1,mm\n0.2,mm\n-0.030,mm\n"
        with patch.object(socket,"socket",side_effect=AssertionError("network")):
            r=summarize_measurements(raw)
        self.assertEqual((r["count"],r["sum"],r["mean"],r["min"],r["max"]),(3,"0.27","0.09","-0.03","0.2"))
        self.assertEqual(r["input_sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(r["provider_calls"],0)

    def test_fraction_oracle_on_signed_data_and_turkish_csv(self):
        nums=[(i*i%18791-9400) for i in range(240)]
        def tr(n): return ("-" if n<0 else "")+f"{abs(n)//1000},{abs(n)%1000:03d}"
        raw=("\ufeffdeger;birim\r\n"+"\r\n".join(tr(n)+";mL" for n in nums)).encode()
        r=summarize_measurements(raw)
        refs=[Fraction(n,1000) for n in nums]
        self.assertEqual(Fraction(r["sum"]),sum(refs))
        self.assertLessEqual(abs(Fraction(r["mean"])-sum(refs)/len(refs)),Fraction(1,2*10**12))
        self.assertEqual(Fraction(r["max"]),max(refs))

    def test_sample_spread_and_mean_standard_error_without_model(self):
        for raw, sd, se in (
            (b"value,unit\n1,mm\n2,mm\n3,mm\n", "1", "0.57735026919"),
            (b"value,unit\n7,mm\n7,mm\n", "0", "0"),
            (b"value,unit\n7,mm\n", None, None),
            (b"value,unit\n999999999999999999.000000000001,mm\n"
             b"999999999999999999.000000000002,mm\n"
             b"999999999999999999.000000000003,mm\n",
             "0.000000000001", "0.000000000001"),
        ):
            with self.subTest(raw=raw), patch.object(socket,"socket",side_effect=AssertionError("network")):
                r=summarize_measurements(raw)
                self.assertEqual(r.get("sample_stddev","missing"),sd)
                self.assertEqual(r.get("mean_standard_error","missing"),se)
                self.assertEqual(r["spread_decimal_places"],12)
                self.assertEqual(r["provider_calls"],0)

    def test_spread_against_independent_fraction_oracle(self):
        nums=[Fraction((i*i%18791-9400),1000) for i in range(240)]
        raw=("value,unit\n"+"\n".join(str(Decimal(n.numerator)/Decimal(n.denominator))+",mL" for n in nums)).encode()
        r=summarize_measurements(raw)
        n=len(nums)
        mean=sum(nums)/n
        variance=sum((x-mean)**2 for x in nums)/(n-1)
        half=Fraction(1,2*10**12)
        for field, exact_squared in (("sample_stddev",variance),("mean_standard_error",variance/n)):
            rounded=Fraction(r[field])
            self.assertLessEqual(max(0,rounded-half)**2,exact_squared)
            self.assertGreaterEqual((rounded+half)**2,exact_squared)

    def test_robust_statistics_do_not_discard_extreme_measurements(self):
        for values, expected_median, expected_mad in (
            ("1,mm\n2,mm\n3,mm\n1000,mm", "2.5", "1"),
            ("-4,mm\n-2,mm\n-2,mm\n0,mm\n9,mm", "-2", "2"),
            ("7,mm", "7", "0"),
            ("0,mm\n0.000000000001,mm", "0.0000000000005", "0.0000000000005"),
        ):
            with self.subTest(values=values), patch.object(socket,"socket",side_effect=AssertionError("network")):
                raw=("value,unit\n"+values+"\n").encode()
                r=summarize_measurements(raw)
                self.assertEqual(r.get("median"),expected_median)
                self.assertEqual(r.get("median_absolute_deviation"),expected_mad)
                self.assertEqual(r["count"],len(values.splitlines()))
                self.assertEqual(r["input_sha256"],hashlib.sha256(raw).hexdigest())
                self.assertEqual(r["provider_calls"],0)
        self.assertEqual(summarize_measurements(b"value,unit\n1,mm\n2,mm\n3,mm\n1000,mm\n")["sum"],"1006")

    def test_robust_statistics_independent_exact_oracle_and_order_invariance(self):
        from statistics import median
        nums=[Fraction((i*i%18791-9400),1000) for i in range(240)]
        ref=median(nums)
        mad=median([abs(x-ref) for x in nums])
        for series in (nums,list(reversed(nums))):
            raw=("value,unit\n"+"\n".join(str(Decimal(x.numerator)/Decimal(x.denominator))+",mL" for x in series)).encode()
            r=summarize_measurements(raw)
            self.assertEqual(Fraction(r["median"]),ref)
            self.assertEqual(Fraction(r["median_absolute_deviation"]),mad)

    def test_mixed_units_formula_missing_and_bad_headers_fail_closed(self):
        for raw in (
            b"value,unit\n1,mg\n2,g\n",b"value,unit\n=1+1,mm\n",
            b"value,unit\n,mm\n",b"value,unit\n1,\n",b"value,unit\nNaN,mm\n",
            b"value,unit\n", b"value,unit,unit\n1,mm,mm\n",
            b'value,unit\n"1,234",mm\n',b"value,unit\n1,mm\n\n2,mm\n"
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                summarize_measurements(raw)

    def test_streamlit_paste_show_result_and_refuse_mixed_unit(self):
        from importlib.util import find_spec
        if not find_spec("streamlit"): self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string("""
from core.cano_measurement_csv import render_measurement_audit
render_measurement_audit(__import__('streamlit'),owner_key='fixture')
""").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.success)
        app.text_area[0].set_value("deger;birim\n1,5;mm\n2,5;mm")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Ortalama: 2 mm", app.success[0].value)
        app.text_area[0].set_value("deger;birim\n1,5;mm\n2,5;cm")
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.success)
        self.assertIn("birim", app.warning[0].value.lower())

    def test_file_upload_path_and_anonymous_visibility(self):
        from contextlib import nullcontext
        from io import BytesIO
        from core.cano_measurement_csv import render_measurement_audit
        class Uploaded(BytesIO):
            @property
            def size(self): return self.getbuffer().nbytes
        class UI:
            def __init__(self): self.output=[]
            def form(self,key,**kw): return nullcontext()
            def caption(self,*a): pass
            def file_uploader(self,*a,**kw): return Uploaded(b"value,unit\n2,mm\n4,mm\n")
            def text_area(self,*a,**kw): return ""
            def form_submit_button(self,*a): return True
            def success(self,value): self.output.append(value)
            def code(self,*a,**kw): pass
        ui=UI()
        render_measurement_audit(ui,owner_key=None)
        self.assertFalse(ui.output)
        render_measurement_audit(ui,owner_key="fixture")
        self.assertIn("Ortalama: 3 mm",ui.output[0])

    def test_summary_refuses_primary_calculation_fault(self):
        from core import cano_measurement_csv as engine
        raw=b"value,unit\n1,mm\n2,mm\n3,mm\n1000,mm\n"
        correct=engine.summarize_measurements(raw)
        with patch.object(engine,"_median",return_value=Decimal(999)):
            with self.assertRaises(ValueError):
                engine.summarize_measurements(raw)
        self.assertEqual(engine.summarize_measurements(raw),correct)

    def test_checked_summary_accepts_exact_fractional_mad_and_quoted_source(self):
        raw=b'\xef\xbb\xbfdeger;birim\r\n"0,000000000001";"mm"\r\n"0,000000000002";mm\r\n'
        report=summarize_measurements(raw)
        self.assertEqual(report["median"],"0.0000000000015")
        self.assertEqual(report["median_absolute_deviation"],"0.0000000000005")
        self.assertEqual(report["mean"],"0.000000000002")
