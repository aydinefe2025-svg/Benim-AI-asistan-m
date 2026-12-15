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

    def test_huge_integer_stl_dimensions_rejected(self):
        m=self.module()
        for value in (10**1000, -(10**1000)):
            with self.subTest(sign=value>0),self.assertRaises(ValueError):
                m.export_box_stl(value,2,3)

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


@unittest.skipUnless(importlib.util.find_spec("streamlit"),"Streamlit required in dedicated offline acceptance")
class LocalTranscriptionCADPanelTests(unittest.TestCase):
    def test_explicit_owner_tools_and_input_isolation(self):
        import json
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        from core.agent_colony import AgentColony
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"fixture.sqlite"
            model_dir=Path(tmp)/"model"; model_dir.mkdir()
            c=AgentColony(db); a=c.create_founder("Fixture","isolated")
            before=db.read_bytes()
            owner="oidc_"+"a"*64
            app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_offline_workspace import render_offline_workspace
c=AgentColony({str(db)!r})
render_offline_workspace(st,c,{a!r},owner_key=st.session_state.get("owner",{owner!r}))
""")
            out=io.BytesIO()
            with wave.open(out,"wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b"\x00\x10"*16000)
            raw=out.getvalue()
            cad="Yerel STL üretimi"
            asr="Yerel konuşma tanıma"
            with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_CAD_ENABLED":"1",
                           "CANO_LOCAL_ASR_ENABLED":"1","CANO_LOCAL_ASR_MODEL_DIR":str(model_dir)}), \
                 patch("core.cano_local_transcription.transcribe",return_value={"text":"fixture","provider_calls":0}) as infer, \
                 patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.run()
                self.assertIn(cad,app.selectbox[0].options)
                self.assertIn(asr,app.selectbox[0].options)
                app.selectbox[0].select(cad).run()
                self.assertFalse(app.json)
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error)
                self.assertEqual(json.loads(app.json[0].value)["triangles"],12)
                self.assertEqual(len(app.get("download_button")),1)
                app.selectbox[0].select(asr).run()
                infer.assert_not_called()
                app.file_uploader[0].set_value(("voice.wav",raw,"audio/wav"))
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error)
                self.assertEqual(json.loads(app.json[0].value)["text"],"fixture")
                infer.assert_called_once_with(raw,"tr",model_dir=model_dir)
                app.session_state["owner"]="oidc_"+"b"*64
                app.run()
                self.assertFalse(app.json)
                app.selectbox[0].select(asr).run()
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertEqual(infer.call_count,1)
                app.session_state["owner"]="unverified"
                app.run()
                self.assertNotIn(cad,app.selectbox[0].options)
                self.assertNotIn(asr,app.selectbox[0].options)
                provider.assert_not_called()
            self.assertEqual(db.read_bytes(),before)


    def test_operator_language_route_has_no_silent_fallback(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from core import cano_offline_workspace as m
        owner="oidc_"+"a"*64
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            tiny=root/"tiny"; tiny.mkdir()
            small=root/"small"; small.mkdir()
            medium=root/"medium"; medium.mkdir()
            config={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_ASR_ENABLED":"1",
                    "CANO_LOCAL_ASR_MODEL_DIR":str(tiny),
                    "CANO_LOCAL_ASR_PROFILE":"bilingual",
                    "CANO_LOCAL_ASR_SMALL_DIR":str(small),
                    "CANO_LOCAL_ASR_MEDIUM_DIR":str(medium)}
            self.assertTrue(hasattr(m,"_local_asr_route"),"Owner ASR route missing")
            with patch.dict("os.environ",config,clear=True):
                self.assertEqual(m._local_asr_route(owner,"tr"),(medium,"medium"))
                self.assertEqual(m._local_asr_route(owner,"en"),(small,"small"))
                self.assertIsNone(m._local_asr_route("anonymous","tr"))
                with patch.dict("os.environ",{"CANO_LOCAL_ASR_MEDIUM_DIR":str(root/"missing")}):
                    self.assertIsNone(m._local_asr_route(owner,"tr"))
                    self.assertIsNone(m._local_asr_route(owner,"en"))
                with patch.dict("os.environ",{"CANO_LOCAL_ASR_PROFILE":"invalid"}):
                    self.assertIsNone(m._local_asr_route(owner,"tr"))
                with patch.dict("os.environ",{"CANO_LOCAL_ASR_PROFILE":"tiny"}):
                    self.assertEqual(m._local_asr_route(owner,"tr"),(tiny,"tiny"))
                with patch.dict("os.environ",{"CANO_LOCAL_ASR_ENABLED":"0"}):
                    self.assertIsNone(m._local_asr_route(owner,"tr"))


    def test_turbo_route_is_explicit_and_missing_model_never_downgrades(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from core import cano_offline_workspace as m
        owner="oidc_"+"a"*64
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            small=root/"small"; small.mkdir()
            turbo=root/"turbo"; turbo.mkdir()
            config={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_ASR_ENABLED":"1",
                    "CANO_LOCAL_ASR_PROFILE":"turbo_bilingual",
                    "CANO_LOCAL_ASR_SMALL_DIR":str(small),"CANO_LOCAL_ASR_TURBO_DIR":str(turbo)}
            with patch.dict("os.environ",config,clear=True):
                self.assertEqual(m._local_asr_route(owner,"tr"),(turbo,"turbo"))
                self.assertEqual(m._local_asr_route(owner,"en"),(small,"small"))
                self.assertIsNone(m._local_asr_route("anonymous","tr"))
                for bad in (str(root/"missing"),str(small),"relative"):
                    with patch.dict("os.environ",{"CANO_LOCAL_ASR_TURBO_DIR":bad}):
                        self.assertIsNone(m._local_asr_route(owner,"tr"))
                        self.assertIsNone(m._local_asr_route(owner,"en"))

    def test_studio_microphone_and_local_voice_without_colony_or_model(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        from core import cano_offline_workspace as workspace
        self.assertTrue(hasattr(workspace, "render_studio_voice"), "Studio voice entry is missing")
        with TemporaryDirectory() as tmp:
            model_dir=Path(tmp)/"model"; model_dir.mkdir()
            executable=Path(tmp)/"espeak-ng"; executable.write_bytes(b"fixture")
            out=io.BytesIO()
            with wave.open(out,"wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b"\x00\x10"*16000)
            raw=out.getvalue()
            audio=SimpleNamespace(size=len(raw), getvalue=lambda:raw)
            owner="oidc_"+"a"*64
            app=AppTest.from_string(f"""
import streamlit as st
from core.cano_offline_workspace import render_studio_voice
render_studio_voice(st, owner_key=st.session_state.get("owner",{owner!r}))
""")
            config={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_ASR_ENABLED":"1",
                    "CANO_LOCAL_ASR_MODEL_DIR":str(model_dir),"CANO_LOCAL_ASR_PROFILE":"tiny",
                    "CANO_LOCAL_VOICE_ENABLED":"1","CANO_LOCAL_VOICE_EXECUTABLE":str(executable)}
            def button(label):
                return next(x for x in app.button if x.label==label)
            with patch.dict(os.environ,config,clear=True), \
                 patch("streamlit.audio_input",return_value=audio) as microphone, \
                 patch("core.cano_local_transcription.transcribe",return_value={"text":"Merhaba CANO","provider_calls":0}) as infer, \
                 patch("core.cano_local_voice.synthesize",return_value=b"fixture-audio") as synth, \
                 patch("core.cano_local_voice.inspect_wav",return_value={"frames":100,"provider_calls":0}):
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertTrue(microphone.called)
                infer.assert_not_called()
                synth.assert_not_called()
                button("Konuşmayı yazıya çevir").click().run()
                self.assertFalse(app.exception,app.exception)
                infer.assert_called_once_with(raw,"tr",model_dir=model_dir)
                self.assertTrue(any(x.value=="Merhaba CANO" for x in app.text))
                app.file_uploader[0].set_value(("also.wav",raw,"audio/wav"))
                button("Konuşmayı yazıya çevir").click().run()
                self.assertTrue(app.error)
                self.assertEqual(infer.call_count,1)
                next(x for x in app.text_area if x.label=="Seslendirilecek metin").set_value("Merhaba")
                button("Yerel sesi üret").click().run()
                self.assertFalse(app.exception,app.exception)
                synth.assert_called_once_with("Merhaba","tr",160,executable=executable)
                self.assertEqual(len(app.get("audio")),1)
                app.session_state["owner"]="unverified"
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.button)
                self.assertFalse(app.get("audio"))
                self.assertEqual(infer.call_count,1)
                self.assertEqual(synth.call_count,1)

