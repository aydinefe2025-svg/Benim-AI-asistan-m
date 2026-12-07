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

    def test_invalid_binary_path_never_runs(self):
        m=self.module()
        from unittest.mock import patch
        with TemporaryDirectory() as tmp,patch("subprocess.run") as run:
            for exe in (Path("espeak-ng"),Path(tmp)/"missing"):
                with self.assertRaises(ValueError):
                    m.synthesize("Merhaba","tr",160,executable=exe)
            run.assert_not_called()
