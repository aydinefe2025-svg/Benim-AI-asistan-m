"""Credentials must be checked independently and never printed."""
import unittest
from core.provider_config import available_providers


class ProviderConfigTests(unittest.TestCase):
    def test_only_google_key_is_sufficient(self):
        self.assertEqual(
            available_providers({"GOOGLE_API_KEY": "a-private-value"}),
            ("Google Gemini (hesap kotası uygulanır)",),
        )

    def test_only_groq_key_is_sufficient(self):
        self.assertEqual(
            available_providers({"GROQ_API_KEY": "a-private-value"}),
            ("Groq GPT-OSS (sağlayıcı kotası uygulanır)",),
        )

    def test_openrouter_is_listed_only_when_its_key_is_present(self):
        self.assertEqual(
            available_providers({"OPENROUTER_API_KEY": "private"}),
            ("OpenRouter ücretsiz model havuzu (50 istek/gün sınırı)",),
        )

    def test_missing_or_blank_keys_are_not_available(self):
        self.assertEqual(available_providers({}), ())
        self.assertEqual(available_providers({"GOOGLE_API_KEY": "   "}), ())

    def test_local_models_are_available_without_credentials(self):
        self.assertEqual(
            available_providers({}, ["qwen3:8b"]),
            ("Ollama (Yerel): qwen3:8b",),
        )

    def test_lora_is_listed_only_when_the_local_service_is_verified(self):
        self.assertEqual(
            available_providers({}, trained_lora_available=True),
            ("LoRA (Yerel · Qwen3-8B deneysel)",),
        )
        self.assertEqual(available_providers({}), ())

    def test_unavailable_secret_storage_is_graceful(self):
        class NoFile:
            def __getitem__(self, key):
                raise FileNotFoundError("No secrets file")
        self.assertEqual(available_providers(NoFile()), ())



import unittest
from unittest.mock import patch
from core.provider_config import available_providers, configured_credentials
from core.provider_router import build_provider_router, fallback_options

LABEL = "OpenAI (ücretli API)"

class OpenAIProviderTests(unittest.TestCase):
    def test_explicit_selection(self):
        creds = configured_credentials({}, {"OPENAI_API_KEY": "fixture"})
        self.assertEqual(creds, {"OPENAI_API_KEY": "fixture"})
        self.assertEqual(available_providers(creds), (LABEL,))
        self.assertNotIn(LABEL, fallback_options("Groq", creds, ()))
        router = build_provider_router(LABEL, creds, ("qwen3:8b",), allow_fallback=True)
        self.assertEqual(router.primary_provider, "OpenAI")
        self.assertFalse(router.allow_fallback)
        self.assertEqual(router.fallback_chain, [])
    def test_missing_key(self):
        with self.assertRaises(ValueError):
            build_provider_router(LABEL, {}, ())
    def test_real_adapter_payload(self):
        import io
        import json
        from core.openai_chat_client import OpenAIChatClient
        class Response(io.BytesIO):
            status = 200
        payload = {"status": "completed", "model": "gpt-6.1-terra",
                   "output": [{"type":"message", "content":[{"type":"output_text","text":"42"}]}]}
        with patch("core.openai_chat_client._open", return_value=Response(json.dumps(payload).encode())) as transport:
            client = OpenAIChatClient("fixture")
            self.assertEqual(client.chat("gpt-6.1-terra", "Answer briefly", "6 times 7"), "42")
            request = transport.call_args.args[0]
            body = json.loads(request.data)
            self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
            self.assertEqual(request.get_method(), "POST")
            self.assertFalse(body["store"])
            self.assertEqual(body["max_output_tokens"], 8192)
            self.assertEqual(body["reasoning"], {"effort": "low"})
            self.assertEqual(body["model"], "gpt-6.1-terra")
    def test_incomplete_reason_is_safe_and_distinct(self):
        import io
        import json
        from core.provider_failure import failure_diagnostics, safe_failure_message
        class Response(io.BytesIO):
            status = 200
        payload = {"status": "incomplete",
                   "incomplete_details": {"reason": "max_output_tokens"},
                   "output": [{"type": "reasoning", "summary": []}]}
        router = build_provider_router(LABEL, {"OPENAI_API_KEY": "fixture"}, ())
        with patch("core.openai_chat_client._open", return_value=Response(json.dumps(payload).encode())):
            with self.assertRaises(RuntimeError) as cm:
                router.chat("gpt-6.1-terra", "Answer briefly", "hello")
        self.assertEqual(failure_diagnostics(cm.exception), (None, "max_output_tokens"))
        self.assertIn("token", safe_failure_message(cm.exception))
    def test_completed_refusal_is_visible(self):
        import io
        import json
        from core.openai_chat_client import OpenAIChatClient
        class Response(io.BytesIO):
            status = 200
        payload = {"status": "completed", "output": [{"type": "message",
                   "content": [{"type": "refusal", "refusal": "Bu konuda yardımcı olamam."}]}]}
        with patch("core.openai_chat_client._open", return_value=Response(json.dumps(payload).encode())):
            self.assertEqual(OpenAIChatClient("fixture").chat("gpt-6.1-terra", "system", "hello"),
                             "Bu konuda yardımcı olamam.")
    def test_redirect_is_rejected(self):
        from core.openai_chat_client import _RejectRedirect
        self.assertIsNone(_RejectRedirect().redirect_request(None, None, 302, "", {}, "https://example.com"))
    def test_failure_sanitized(self):
        from urllib.error import HTTPError
        from core.openai_chat_client import OpenAIChatClient
        error = HTTPError("https://api.openai.com/v1/responses", 401, "fixture", None, None)
        with patch("core.openai_chat_client._open", side_effect=error):
            with self.assertRaises(RuntimeError) as cm:
                OpenAIChatClient("fixture").chat("gpt-6.1-terra", "system", "hello")
            self.assertEqual(cm.exception.status_code, 401)
            self.assertNotIn("fixture", str(cm.exception))

if __name__ == "__main__":
    unittest.main()
