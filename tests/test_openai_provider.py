import unittest
from unittest.mock import patch
from core.provider_config import available_providers, configured_credentials, workspace_provider_options, OFFLINE_WORKSPACE
from core.provider_router import build_provider_router, fallback_options

LABEL = "OpenAI (ücretli API)"

class OpenAIProviderTests(unittest.TestCase):
    def test_explicit_selection(self):
        creds = configured_credentials({}, {"OPENAI_API_KEY": "fixture"})
        self.assertEqual(creds, {"OPENAI_API_KEY": "fixture"})
        self.assertEqual(available_providers(creds), (LABEL,))
        self.assertEqual(workspace_provider_options((LABEL,)), (OFFLINE_WORKSPACE, LABEL))
        self.assertNotIn(LABEL, fallback_options("Groq", creds, ()))
        router = build_provider_router(LABEL, creds, ("qwen3:8b",), allow_fallback=True)
        self.assertEqual(router.primary_provider, "OpenAI")
        self.assertFalse(router.allow_fallback)
        self.assertEqual(router.fallback_chain, [])
    def test_missing_key(self):
        with self.assertRaises(ValueError):
            build_provider_router(LABEL, {}, ())
    def test_real_adapter_payload(self):
        from core.openai_chat_client import OpenAIChatClient
        class Response:
            status_code = 200
            def json(self):
                return {"status": "completed", "model": "gpt-6.1-terra",
                        "output": [{"type":"message", "content":[{"type":"output_text","text":"42"}]}]}
        with patch("core.openai_chat_client.requests.post", return_value=Response()) as post:
            client = OpenAIChatClient("fixture")
            self.assertEqual(client.chat("gpt-6.1-terra", "Answer briefly", "6 times 7"), "42")
            kw = post.call_args.kwargs
            self.assertFalse(kw["json"]["store"])
            self.assertFalse(kw["allow_redirects"])
            self.assertEqual(kw["json"]["max_output_tokens"], 1500)
            self.assertEqual(kw["json"]["model"], "gpt-6.1-terra")
    def test_failure_sanitized(self):
        from core.openai_chat_client import OpenAIChatClient
        class Response:
            status_code = 401
        with patch("core.openai_chat_client.requests.post", return_value=Response()):
            with self.assertRaises(RuntimeError) as cm:
                OpenAIChatClient("fixture").chat("gpt-6.1-terra", "system", "hello")
            self.assertEqual(cm.exception.status_code, 401)
            self.assertNotIn("fixture", str(cm.exception))
