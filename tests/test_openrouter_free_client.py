import json
import unittest
import urllib.error
from unittest.mock import patch

from core.openrouter_free_client import OpenRouterError, OpenRouterFreeClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.payload if size<0 else self.payload[:size]


class OpenRouterFreeClientTests(unittest.TestCase):
    def test_request_is_forced_to_free_pool_and_caps_output(self):
        body = json.dumps({
            "model": "vendor/model-free:free",
            "choices": [{"message": {"content": "Merhaba"}}],
        }).encode()
        client = OpenRouterFreeClient("secret-test-key", max_output_tokens=320)
        with patch("core.openrouter_free_client._open", return_value=FakeResponse(body)) as call:
            answer = client.chat("paid/model-name", "system", "question")
        request = call.call_args.args[0]
        payload = json.loads(request.data.decode())
        self.assertEqual(payload["model"], "openrouter/free")
        self.assertEqual(payload["max_tokens"], 320)
        self.assertEqual(answer, "Merhaba")
        self.assertEqual(client.last_model_used, "vendor/model-free:free")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-test-key")

    def test_provider_errors_never_expose_key_or_response_body(self):
        client = OpenRouterFreeClient("secret-test-key")
        error = urllib.error.HTTPError(
            client.endpoint, 401, "unauthorized", {}, None
        )
        with patch("core.openrouter_free_client._open", side_effect=error):
            with self.assertRaises(OpenRouterError) as result:
                client.chat("openrouter/free", "system", "prompt")
        self.assertNotIn("secret-test-key", str(result.exception))
        self.assertNotIn("unauthorized", str(result.exception))
        self.assertEqual(result.exception.status_code, 401)

    def test_invalid_provider_response_is_classified_without_details(self):
        client = OpenRouterFreeClient("secret-test-key")
        with patch("core.openrouter_free_client._open", return_value=FakeResponse(b"{}")):
            with self.assertRaises(OpenRouterError) as result:
                client.chat("openrouter/free", "system", "prompt")
        self.assertEqual(result.exception.failure_kind, "response")
        self.assertNotIn("secret-test-key", str(result.exception))

    def test_invalid_credentials_and_output_limit_are_rejected(self):
        with self.assertRaises(ValueError):
            OpenRouterFreeClient(" ")
        with self.assertRaises(ValueError):
            OpenRouterFreeClient("key", max_output_tokens=0)


class TransportSafetyTests(unittest.TestCase):
    def test_declared_oversize_rejected_before_read_and_network_errors_redacted(self):
        import http.client
        from unittest.mock import Mock
        client=OpenRouterFreeClient("fixture")
        response=FakeResponse(b"")
        response.headers={"Content-Length":"1048577"}
        response.read=Mock(side_effect=ConnectionResetError("private diagnostic"))
        with patch("core.openrouter_free_client._open",return_value=response):
            with self.assertRaises(OpenRouterError) as outcome:
                client.chat("ignored","system","question")
        self.assertEqual(outcome.exception.failure_kind,"response")
        response.read.assert_not_called()
        for error in (ConnectionResetError("private diagnostic"),http.client.IncompleteRead(b"private",12)):
            response.headers={}
            response.read=Mock(side_effect=error)
            with patch("core.openrouter_free_client._open",return_value=response):
                with self.assertRaises(OpenRouterError) as outcome:
                    client.chat("ignored","system","question")
            self.assertEqual(outcome.exception.failure_kind,"network")
            self.assertNotIn("private",str(outcome.exception))


    def test_real_redirect_does_not_forward_authorization(self):
        # Real HTTP transport, loopback-only fixtures, never a real credential.
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        seen=[]
        class Destination(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(200); self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"redirected"}}]}')
            def log_message(self,*args): pass
        destination=ThreadingHTTPServer(("127.0.0.1",0),Destination)
        class Source(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(302)
                self.send_header("Location",f"http://127.0.0.1:{destination.server_port}/destination")
                self.end_headers()
            def log_message(self,*args): pass
        source=ThreadingHTTPServer(("127.0.0.1",0),Source)
        for server in (destination,source):
            Thread(target=server.serve_forever,daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        client=OpenRouterFreeClient("fixture-not-a-secret")
        client.endpoint=f"http://127.0.0.1:{source.server_port}/redirect"
        with self.assertRaises(OpenRouterError) as result:
            client.chat("ignored","system","question")
        self.assertEqual(seen,[])
        self.assertEqual(result.exception.status_code,302)

    def test_response_body_size_is_bounded(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        payload=json.dumps({"choices":[{"message":{"content":"x"*1048577}}]}).encode()
        class Source(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(200)
                self.send_header("Content-Length",str(len(payload)))
                self.end_headers()
                try: self.wfile.write(payload)
                except (BrokenPipeError,ConnectionResetError): pass
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Source)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client=OpenRouterFreeClient("fixture")
        client.endpoint=f"http://127.0.0.1:{server.server_port}/oversized"
        with self.assertRaises(OpenRouterError) as result:
            client.chat("ignored","system","question")
        self.assertEqual(result.exception.failure_kind,"response")


if __name__ == "__main__":
    unittest.main()

