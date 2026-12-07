"""Acceptance contracts for bounded local speech recognition and CAD export."""
import hashlib
import importlib.util
import io
import math
import struct
import unittest
import wave


class LocalTranscriptionTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_local_transcription"),"Local transcription missing")
        from core import cano_local_transcription
        return cano_local_transcription

    def test_pcm_normalization_and_duration_bounds(self):
        m=self.module()
        def wav(rate=16000,channels=1,width=2,seconds=1):
            out=io.BytesIO()
            with wave.open(out,"wb") as w:
                w.setnchannels(channels); w.setsampwidth(width); w.setframerate(rate)
                w.writeframes(b"\x00\x10"*int(rate*seconds)*channels)
            return out.getvalue()
        raw=wav()
        samples=m.decode_pcm(raw)
        self.assertEqual(len(samples),16000)
        self.assertAlmostEqual(float(samples[0]),0.125)
        for bad in (b"bad",raw[:-2],wav(channels=2),wav(rate=8000),wav(seconds=31)):
            with self.subTest(size=len(bad)), self.assertRaises(ValueError):
                m.decode_pcm(bad)

    def test_request_and_model_path_bounds(self):
        m=self.module()
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp,patch("builtins.__import__", wraps=__import__) as imports:
            for path in (Path("relative"),Path(tmp)/"missing"):
                with self.assertRaises(ValueError):
                    m.validate_model_dir(path)
        for language in ("auto","--help",None):
            with self.assertRaises(ValueError):
                m.validate_language(language)


class LocalCADTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_local_cad"),"Local CAD exporter missing")
        from core import cano_local_cad
        return cano_local_cad

    def test_box_binary_stl_geometry(self):
        m=self.module()
        result=m.export_box_stl(10,20,30)
        self.assertEqual(result,m.export_box_stl(10,20,30))
        self.assertEqual(len(result),84+12*50)
        self.assertEqual(struct.unpack_from("<I",result,80)[0],12)
        triangles=[struct.unpack_from("<12fH",result,84+i*50) for i in range(12)]
        vertices=[t[j:j+3] for t in triangles for j in (3,6,9)]
        self.assertEqual(tuple(min(v[k] for v in vertices) for k in range(3)),(0,0,0))
        self.assertEqual(tuple(max(v[k] for v in vertices) for k in range(3)),(10,20,30))
        def cross(a,b):
            return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
        volume=0
        for t in triangles:
            a,b,c=t[3:6],t[6:9],t[9:12]
            volume+=sum(x*y for x,y in zip(a,cross(b,c)))/6
        self.assertAlmostEqual(volume,6000)
        edges={}
        for t in triangles:
            a,b,c=t[3:6],t[6:9],t[9:12]
            for u,v in ((a,b),(b,c),(c,a)):
                e=tuple(sorted((u,v)));edges[e]=edges.get(e,0)+1
        self.assertTrue(all(n==2 for n in edges.values()))
        for args in ((0,1,1),(-1,2,3),(True,2,3),(math.nan,2,3),(10001,2,3)):
            with self.subTest(args=args),self.assertRaises(ValueError):
                m.export_box_stl(*args)
