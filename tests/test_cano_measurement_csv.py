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
