import importlib
import math
import unittest
from io import BytesIO
from PIL import Image


class SemanticVisionTests(unittest.TestCase):
    def module(self):
        from importlib.util import find_spec
        self.assertIsNotNone(find_spec("core.cano_semantic_vision"),"Semantic vision module missing")
        return importlib.import_module("core.cano_semantic_vision")

    def test_bounded_rgb_decode(self):
        m=self.module()
        def make(mode,size,fmt="PNG"):
            b=BytesIO()
            Image.new(mode,size).save(b,format=fmt)
            return b.getvalue()
        self.assertEqual(m.decode_image(make("RGB",(2,3))).size,(2,3))
        self.assertEqual(m.decode_image(make("L",(3,2))).mode,"RGB")
        for raw in (b"bad",b"x"*1048577,make("RGB",(513,1)),
                    make("RGBA",(2,2)),make("RGB",(2,2),"BMP")):
            with self.subTest(size=len(raw)),self.assertRaises(ValueError):
                m.decode_image(raw)

    def test_rank_abstains_and_rejects_nonfinite_or_invalid(self):
        m=self.module()
        labels={0:"cat",1:"dog",2:"bird"}
        r=m.rank_scores([0.8,0.15,0.05],labels,70,10)
        self.assertEqual((r["status"],r["label"]),("matched","cat"))
        self.assertEqual(r["top"][0]["label"],"cat")
        self.assertFalse(r["calibrated_probability"])
        self.assertEqual(r["provider_calls"],0)
        for scores in ([0.4,0.35,0.25],[0.5,0.5,0.0]):
            self.assertEqual(m.rank_scores(scores,labels,30,10)["status"],"unknown")
        for scores in ([math.nan,0.1,0.9],[1.1,-0.1,0],[0.2,0.2,0.2],[True,0,0],[1,0]):
            with self.subTest(scores=scores),self.assertRaises(ValueError):
                m.rank_scores(scores,labels,30,10)
        for a,b in ((True,10),(70,0),(101,10)):
            with self.assertRaises(ValueError):
                m.rank_scores([0.8,0.15,0.05],labels,a,b)
