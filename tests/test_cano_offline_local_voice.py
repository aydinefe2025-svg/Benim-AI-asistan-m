"""Local speech acceptance: no production data or provider credentials."""
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave


class LocalVoiceTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(find_spec("core.cano_local_voice"),"Local voice engine missing")
        from core import cano_local_voice
        return cano_local_voice

    def test_text_and_voice_bounds(self):
        m=self.module()
        self.assertEqual(m.validate_request("Merhaba CANO", "tr", 160),("Merhaba CANO","tr",160))
        self.assertEqual(m.validate_request("  Hello  ", "en", 140),("Hello","en",140))
        for args in (("", "tr",160),("x"*501,"tr",160),("x\x00y","tr",160),
                     ("x","--help",160),("x","tr",True),("x","en",300)):
            with self.subTest(args=args),self.assertRaises(ValueError):
                m.validate_request(*args)

    def test_valid_wav_and_reject_truncated_or_silent(self):
        m=self.module()
        def wav(samples):
            out=BytesIO()
            with wave.open(out,"wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(22050)
                stream.writeframes(samples)
            return out.getvalue()
        raw=wav(b"\x01\x00\xff\xff"*100)
        self.assertEqual(m.inspect_wav(raw)["frames"],200)
        self.assertEqual(m.inspect_wav(raw)["sample_rate_hz"],22050)
        self.assertEqual(m.inspect_wav(raw)["provider_calls"],0)
        for bad in (b"not wav",raw[:-3],wav(b"\x00\x00"*100),b"x"*8388609):
            with self.subTest(length=len(bad)),self.assertRaises(ValueError):
                m.inspect_wav(bad)

    def test_windows_portable_voice_uses_trusted_sibling_data(self):
        m=self.module()
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            executable=Path(tmp)/"espeak-ng.exe"
            executable.write_bytes(b"fixture")
            (Path(tmp)/"espeak-ng-data").mkdir()
            def run(argv, **kwargs):
                self.assertIn("--path="+tmp,argv)
                self.assertEqual(kwargs["input"],b"Hello CANO")
                self.assertFalse(kwargs["shell"])
                with wave.open(argv[argv.index("-w")+1],"wb") as stream:
                    stream.setnchannels(1)
                    stream.setsampwidth(2)
                    stream.setframerate(22050)
                    stream.writeframes(b"\x01\x00"*200)
            with patch("subprocess.run",side_effect=run):
                audio=m.synthesize("Hello CANO","en",150,executable=executable)
                self.assertEqual(m.inspect_wav(audio)["frames"],200)

    def test_invalid_binary_path_never_runs(self):
        m=self.module()
        from unittest.mock import patch
        with TemporaryDirectory() as tmp,patch("subprocess.run") as run:
            for exe in (Path("espeak-ng"),Path(tmp)/"missing"):
                with self.assertRaises(ValueError):
                    m.synthesize("Merhaba","tr",160,executable=exe)
            run.assert_not_called()


class LocalVoicePanelTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("streamlit"),"Streamlit not installed; required in dedicated offline and actual voice acceptance")
    def test_explicit_owner_opt_in_and_no_automatic_synthesis(self):
        import os
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        from core.agent_colony import AgentColony
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"fixture.sqlite"
            executable=Path(tmp)/"espeak-ng"
            executable.write_bytes(b"fixture")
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
            label="Yerel ses üretimi"
            with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"required",
                           "CANO_LOCAL_VOICE_ENABLED":"1","CANO_LOCAL_VOICE_EXECUTABLE":str(executable)}), \
                 patch("core.cano_local_voice.synthesize",return_value=b"fixture-audio") as synth, \
                 patch("core.cano_local_voice.inspect_wav",return_value={"provider_calls":0,"frames":100}), \
                 patch.object(AgentColony,"run",side_effect=AssertionError("provider called")) as provider:
                app.run()
                self.assertIn(label,app.selectbox[0].options)
                app.selectbox[0].select(label).run()
                self.assertFalse(app.exception)
                synth.assert_not_called()
                app.text_area[0].set_value("Merhaba CANO")
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error)
                synth.assert_called_once_with("Merhaba CANO","tr",160,executable=executable)
                self.assertEqual(len(app.get("audio")),1)
                app.session_state["owner"]="oidc_"+"b"*64
                app.run()
                self.assertFalse(app.get("audio"))
                app.selectbox[0].select(label).run()
                app.button[0].click().run()
                self.assertTrue(app.error)
                self.assertEqual(synth.call_count,1)
                app.session_state["owner"]="unverified"
                app.run()
                self.assertNotIn(label,app.selectbox[0].options)
                app.session_state["owner"]=owner
                with patch.dict(os.environ,{"CANO_LOCAL_VOICE_ENABLED":"0"}):
                    app.run()
                    self.assertNotIn(label,app.selectbox[0].options)
                provider.assert_not_called()
            self.assertEqual(db.read_bytes(),before)

    @unittest.skipUnless(find_spec("streamlit"), "Streamlit required")
    def test_chat_reply_read_aloud_is_explicit_local_and_owner_scoped(self):
        from unittest.mock import patch
        from streamlit.testing.v1 import AppTest
        with TemporaryDirectory() as tmp:
            executable=Path(tmp)/"espeak-ng"
            executable.write_bytes(b"fixture")
            owner="oidc_"+"a"*64
            app=AppTest.from_string(f"""
import streamlit as st
from core.cano_offline_workspace import render_chat_reply_voice
render_chat_reply_voice(st, owner_key=st.session_state.get("owner",{owner!r}),
    messages=st.session_state.get("messages",[{{"role":"user","content":"Soru"}},{{"role":"assistant","content":"Merhaba Mahmut"}}]))
""")
            config={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_VOICE_ENABLED":"1",
                    "CANO_LOCAL_VOICE_EXECUTABLE":str(executable)}
            with patch.dict("os.environ",config,clear=True), \
                 patch("core.cano_local_voice.synthesize",return_value=b"fixture-audio") as synth, \
                 patch("core.cano_local_voice.inspect_wav",return_value={"frames":100,"provider_calls":0}):
                app.run()
                self.assertFalse(app.exception,app.exception)
                synth.assert_not_called()
                next(x for x in app.button if x.label=="Son yanıtı seslendir").click().run()
                self.assertFalse(app.exception,app.exception)
                synth.assert_called_once_with("Merhaba Mahmut","tr",160,executable=executable)
                self.assertEqual(len(app.get("audio")),1)
                app.session_state["messages"]=[{"role":"assistant","content":"x"*501}]
                app.run()
                self.assertFalse(app.exception,app.exception)
                self.assertEqual(synth.call_count,1)
                self.assertFalse(app.get("audio"))
                next(x for x in app.button if x.label=="İlk 500 karakteri seslendir").click().run()
                self.assertFalse(app.exception,app.exception)
                synth.assert_called_with("x"*500,"tr",160,executable=executable)
                app.session_state["messages"]=[{"role":"assistant","content":"Eski yanıt"},{"role":"user","content":"Yeni soru"}]
                app.run()
                self.assertFalse(app.button)
                app.session_state["messages"]=[{"role":"assistant","content":"Gizli yanıt"}]
                app.session_state["owner"]="unverified"
                app.run()
                self.assertFalse(app.button)
                self.assertFalse(app.get("audio"))
                self.assertEqual(synth.call_count,2)

