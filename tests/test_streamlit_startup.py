"""Exercise actual app startup with an isolated fake Streamlit frontend.

Missing credentials now select the model-free workspace; authentication and
storage checks remain separate, and selecting a cloud provider is explicit.
"""
import os
import runpy
from contextlib import nullcontext
import sys
import types
import unittest
from unittest.mock import Mock, patch
from pathlib import Path

from core.provider_config import OFFLINE_WORKSPACE

APP = Path(__file__).resolve().parents[1] / "app.py"


class StopRequested(Exception):
    pass


class MissingSecretsTests(unittest.TestCase):
    def _launch(self, secrets, *, explicit_cloud=False):
        errors = []
        streamlit = types.ModuleType("streamlit")
        streamlit.secrets = secrets
        streamlit.set_page_config = lambda **kw: None
        streamlit.error = lambda msg: errors.append(str(msg))
        streamlit.stop = lambda: (_ for _ in ()).throw(StopRequested())
        streamlit.title = lambda *a, **kw: None
        # The primary CANO cockpit is visible on app startup. The fake
        # Streamlit implementation must support the documented read-only
        # widgets it renders, not just the former sidebar.
        streamlit.header = lambda *a, **kw: None
        streamlit.columns = lambda n: [streamlit for _ in range(n)]
        streamlit.metric = lambda *a, **kw: None
        streamlit.info = lambda *a, **kw: None
        streamlit.warning = lambda *a, **kw: None
        streamlit.caption = lambda *a, **kw: None
        streamlit.markdown = lambda *a, **kw: None
        streamlit.chat_input = Mock(return_value=None)
        streamlit.container = lambda *a, **kw: nullcontext()
        streamlit.file_uploader = lambda *a, **kw: None
        streamlit.download_button = lambda *a, **kw: None
        streamlit.caption = lambda *a, **kw: None
        streamlit.text_area = lambda *a, **kw: ""
        streamlit.text_input = lambda *a, **kw: ""
        streamlit.button = lambda *a, **kw: False
        # Smoke test includes the new bounded Streamlit laboratory widgets.
        streamlit.slider = lambda *a, **kw: kw.get("value", a[3] if len(a) > 3 else a[2])
        streamlit.number_input = lambda *a, **kw: kw.get("value", 0)
        streamlit.divider = lambda *a, **kw: None
        streamlit.dataframe = lambda *a, **kw: None
        streamlit.checkbox = lambda *a, **kw: False
        streamlit.form = lambda *a, **kw: nullcontext()
        streamlit.form_submit_button = lambda *a, **kw: False
        streamlit.rerun = lambda *a, **kw: None
        class FakeSessionState(dict):
            def __getattr__(self, name):
                return self[name]
            def __setattr__(self, name, value):
                self[name] = value
        streamlit.session_state = FakeSessionState(messages=[])
        notices = []
        offered = []
        def select_model(label, options):
            offered.extend(options)
            if explicit_cloud:
                return next(option for option in options if "Groq" in option)
            return options[0]
        streamlit.sidebar = types.SimpleNamespace(
            page_link=lambda *a, **kw: None,
            expander=lambda *a, **kw: nullcontext(),
            caption=lambda *a, **kw: None,
            title=lambda *a: None,
            selectbox=select_model,
            info=lambda msg: notices.append(str(msg)),
            success=lambda *a: None,
            button=lambda *a, **kw: False,
        )
        requests = types.ModuleType("requests")
        requests.get = Mock(side_effect=AssertionError("Unexpected startup network call"))
        requests.post = Mock(side_effect=AssertionError("Unexpected startup network call"))
        groq = types.ModuleType("groq")
        groq.Groq = Mock(side_effect=AssertionError("Unexpected startup model call"))
        # Simulate successful empty localStorage hydration, not a real browser.
        with patch.dict(os.environ, {"GROQ_API_KEY": "", "GOOGLE_API_KEY": "",
                                    "OPENROUTER_API_KEY": ""}), \
             patch("core.browser_memory.browser_memory_component",
                   return_value={"status": "ok", "payload": ""}), \
             patch("core.cano_command_center.browser_colony_component",
                   return_value={"status": "ok", "payload": ""}), \
             patch.dict(sys.modules, {"streamlit": streamlit, "requests": requests, "groq": groq}), \
             patch("core.ollama_client.OllamaClient.list_models", return_value=[]), \
             patch("core.trained_lora_client.trained_lora_metadata", return_value=None), \
             patch("core.provider_router.build_provider_router") as router:
            state = runpy.run_path(str(APP), run_name="__main__")
            router.assert_not_called()
            if not explicit_cloud:
                with self.assertRaisesRegex(RuntimeError, "Modelsiz"):
                    state["_new_provider_router"]()
                router.assert_not_called()
        self.assertEqual(errors, [])
        streamlit.chat_input.assert_called_once()
        requests.get.assert_not_called()
        requests.post.assert_not_called()
        groq.Groq.assert_not_called()
        return state, offered, notices

    def _assert_offline(self, secrets):
        state, offered, notices = self._launch(secrets)
        self.assertEqual(offered[0], OFFLINE_WORKSPACE)
        self.assertEqual(state["secilen_model"], OFFLINE_WORKSPACE)
        self.assertIs(state["_model_enabled"], False)
        self.assertEqual(state["_workspace_credentials"], {})
        self.assertTrue(any("Modelsiz" in notice for notice in notices))
        return offered

    def test_missing_both_keys_opens_model_free_workspace(self):
        self.assertEqual(self._assert_offline({}), [OFFLINE_WORKSPACE])

    def test_single_groq_key_keeps_model_free_default(self):
        offered = self._assert_offline({"GROQ_API_KEY": "test-only-value"})
        self.assertEqual(len(offered), 2)
        self.assertIn("Groq", offered[1])

    def test_single_groq_key_supports_explicit_cloud_selection(self):
        state, offered, _ = self._launch({"GROQ_API_KEY": "test-only-value"}, explicit_cloud=True)
        self.assertEqual(offered[0], OFFLINE_WORKSPACE)
        self.assertIn("Groq", state["secilen_model"])
        self.assertIs(state["_model_enabled"], True)

    def test_missing_secrets_file_opens_model_free_workspace(self):
        class NoFile:
            def __getitem__(self, key):
                raise FileNotFoundError("Secrets file absent")

        self.assertEqual(self._assert_offline(NoFile()), [OFFLINE_WORKSPACE])


if __name__ == "__main__":
    unittest.main()
