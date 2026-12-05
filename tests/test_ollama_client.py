import json
import unittest
import urllib.error
from unittest.mock import patch

from core.ollama_client import OllamaClient, OllamaError


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self.body


class OllamaClientTests(unittest.TestCase):
    def test_list_models_parses_tags(self):
        response = FakeResponse(json.dumps({
            "models": [{"name": "qwen3:8b"}, {"name": "tinyllama:latest"}]
        }).encode())
        with patch("urllib.request.urlopen", return_value=response):
            self.assertEqual(
                OllamaClient().list_models(),
                ["qwen3:8b", "tinyllama:latest"],
            )

    def test_chat_parses_content(self):
        response = FakeResponse(json.dumps({
            "message": {"content": "  Araştırma taslağı  "}
        }).encode())
        with patch("urllib.request.urlopen", return_value=response) as mocked:
            answer = OllamaClient().chat("qwen3:8b", "system", "question")
        self.assertEqual(answer, "Araştırma taslağı")
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        payload = json.loads(request.data.decode())
        self.assertEqual(payload["model"], "qwen3:8b")
        self.assertFalse(payload["stream"])

    def test_chat_messages_preserves_conversation_history(self):
        response = FakeResponse(json.dumps({"message": {"content": "Yanıt"}}).encode())
        messages = [
            {"role": "system", "content": "talimat"},
            {"role": "user", "content": "önceki"},
            {"role": "assistant", "content": "yanıt"},
            {"role": "user", "content": "şimdi"},
        ]
        with patch("urllib.request.urlopen", return_value=response) as mocked:
            self.assertEqual(OllamaClient().chat_messages("qwen3:8b", messages), "Yanıt")
        payload = json.loads(mocked.call_args.args[0].data.decode())
        self.assertEqual(payload["messages"], messages)

    def test_chat_messages_rejects_invalid_roles(self):
        with self.assertRaises(ValueError):
            OllamaClient().chat_messages("qwen3:8b", [{"role": "tool", "content": "x"}])

    def test_optional_output_cap_and_think_disabled_are_sent(self):
        response = FakeResponse(json.dumps({
            "message": {"content": "Yanıt"}
        }).encode())
        with patch("urllib.request.urlopen", return_value=response) as mocked:
            OllamaClient(max_output_tokens=128, think=False).chat(
                "qwen3:8b", "system", "question"
            )
        payload = json.loads(mocked.call_args.args[0].data.decode())
        self.assertEqual(payload["options"]["num_predict"], 128)
        self.assertIs(payload["think"], False)

    def test_repeatable_benchmark_mode_is_request_scoped(self):
        response = FakeResponse(json.dumps({"message": {"content": "UNKNOWN"}}).encode())
        with patch("urllib.request.urlopen", return_value=response) as mocked, \
             patch("urllib.request.build_opener") as build:
            build.return_value.open.return_value = response
            client = OllamaClient(repeatable_benchmark=True)
            self.assertEqual(client.chat("qwen3:8b", "system", "question"), "UNKNOWN")
            payload = json.loads(build.return_value.open.call_args.args[0].data.decode())
            self.assertEqual(payload["keep_alive"], 0)
            self.assertIs(payload["think"], False)
            self.assertEqual(payload["options"], {
                "temperature": 0, "seed": 137, "num_ctx": 4096, "num_predict": 160})
            OllamaClient().chat("qwen3:8b", "system", "question")
            normal = json.loads(mocked.call_args.args[0].data.decode())
            self.assertNotIn("keep_alive", normal)
            self.assertNotIn("seed", normal["options"])
            self.assertEqual(normal["options"]["temperature"], 0.2)

    def test_repeatable_benchmark_requires_explicit_boolean_and_fixed_options(self):
        for options in ({"repeatable_benchmark": "true"}, {"repeatable_benchmark": 1},
                        {"repeatable_benchmark": True, "think": True},
                        {"repeatable_benchmark": True, "max_output_tokens": 128}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                OllamaClient(**options)

    def test_local_benchmark_route_is_explicit_and_never_switches_provider(self):
        from core.ollama_client import local_benchmark_route
        for selected, url in (("Groq", "http://127.0.0.1:11434"),
                              ("Ollama (Yerel): missing", "http://127.0.0.1:11434"),
                              ("Ollama (Yerel): qwen3:8b", "https://remote.example")):
            self.assertIsNone(local_benchmark_route(selected, ["qwen3:8b"], url))
        route = local_benchmark_route("Ollama (Yerel): qwen3:8b", ["qwen3:8b"])
        self.assertEqual(route[1], "qwen3:8b")
        self.assertTrue(route[0].repeatable_benchmark)
        self.assertEqual(route[0].base_url, "http://127.0.0.1:11434")

    def test_cold_mode_ignores_environment_proxy(self):
        import os
        from unittest.mock import Mock
        response = FakeResponse(b'{"message":{"content":"ok"}}')
        opener = Mock()
        opener.open.return_value = response
        with patch.dict(os.environ, {"http_proxy": "http://proxy.invalid:8888", "no_proxy": ""}), \
             patch("urllib.request.build_opener", return_value=opener) as build, \
             patch("urllib.request.urlopen", return_value=response) as ordinary:
            self.assertEqual(OllamaClient(repeatable_benchmark=True).chat("qwen3:8b", "system", "probe"), "ok")
        ordinary.assert_not_called()
        opener.open.assert_called_once()
        handlers = build.call_args.args
        self.assertTrue(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in handlers))
        redirect = next(h for h in handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
        with self.assertRaises(urllib.error.HTTPError):
            redirect.redirect_request(None, None, 302, "redirect", {}, "http://remote.invalid")

    def test_invalid_output_cap_is_rejected(self):
        for cap in (0, -1, True, 1.5):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                OllamaClient(max_output_tokens=cap)

    def test_http_errors_keep_status_and_body(self):
        error = urllib.error.HTTPError(
            "http://127.0.0.1:11434/api/tags", 404, "not found", {}, None
        )
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(OllamaError, "HTTP 404"):
                OllamaClient().list_models()


if __name__ == "__main__":
    unittest.main()
