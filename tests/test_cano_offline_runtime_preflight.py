"""Read-only optional-runtime preflight: no activation or secret disclosure."""
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


class RuntimePreflightTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(find_spec("core.cano_runtime_preflight"),"Runtime preflight missing")
        from core import cano_runtime_preflight
        return cano_runtime_preflight

    def test_disabled_and_missing_owner_proof_fail_closed(self):
        m=self.module()
        result=m.inspect_runtime({})
        self.assertEqual(set(result["motors"]),{"stl","step","voice","asr","vision","browser"})
        self.assertTrue(all(v["status"]=="disabled" for v in result["motors"].values()))
        self.assertFalse(result["release_ready"])
        self.assertFalse(result["live_tested"])
        self.assertEqual(result["provider_calls"],0)
        env={"CANO_LOCAL_CAD_ENABLED":"1"}
        self.assertEqual(m.inspect_runtime(env)["motors"]["stl"]["status"],"blocked")

    def test_pinned_dependencies_and_isolation_are_required(self):
        m=self.module()
        env={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_CAD_ENABLED":"1",
             "CANO_LOCAL_STEP_ENABLED":"1","CANO_BROWSER_READER_ENABLED":"1"}
        with patch.object(m,"version",return_value="0.0.0"):
            got=m.inspect_runtime(env)
        self.assertEqual(got["motors"]["stl"]["status"],"configured")
        self.assertEqual(got["motors"]["step"]["status"],"blocked")
        self.assertIn("package:cadquery",got["motors"]["step"]["issues"])
        self.assertIn("browser_isolation_required",got["motors"]["browser"]["issues"])
        with patch.object(m,"version",return_value="2.6.1"):
            self.assertEqual(m.inspect_runtime(env)["motors"]["step"]["status"],"configured")

    def test_missing_model_assets_and_secret_paths_not_disclosed(self):
        m=self.module()
        with TemporaryDirectory() as tmp:
            env={"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_VISION_ENABLED":"1",
                 "CANO_LOCAL_VISION_MODEL_DIR":tmp,"CANO_LOCAL_ASR_ENABLED":"1",
                 "CANO_LOCAL_ASR_PROFILE":"tiny","CANO_LOCAL_ASR_MODEL_DIR":tmp,
                 "CANO_LOCAL_VOICE_ENABLED":"1","CANO_LOCAL_VOICE_EXECUTABLE":str(Path(tmp)/"espeak-ng"),
                 "GROQ_API_KEY":"not-a-real-secret"}
            before=dict(env)
            got=m.inspect_runtime(env)
            self.assertEqual(env,before)
            for name in ("vision","asr","voice"):
                self.assertEqual(got["motors"][name]["status"],"blocked")
            self.assertIn("model_files_missing",got["motors"]["vision"]["issues"])
            self.assertIn("model_files_missing",got["motors"]["asr"]["issues"])
            self.assertNotIn(tmp,json.dumps(got))
            self.assertNotIn("not-a-real-secret",json.dumps(got))
