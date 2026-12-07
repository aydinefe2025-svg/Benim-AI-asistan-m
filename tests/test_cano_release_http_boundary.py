"""Exercise existing provider transports against a real local redirect fixture."""
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request

from core import web_search
from scripts import (cano_autodev_release_finalizer, cano_cycle6_release_runner,
                     cano_cycle6_github_witness, cano_release_eligibility,
                     cano_render_branch_pin)


class ReleaseHTTPBoundaryTests(unittest.TestCase):
    def test_redirects_never_reach_second_endpoint(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(self.path)
                if self.path == "/start":
                    self.send_response(302)
                    self.send_header("Location", "/target")
                else:
                    self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = "http://127.0.0.1:" + str(server.server_port)
                for module in (web_search, cano_autodev_release_finalizer,
                               cano_cycle6_release_runner, cano_cycle6_github_witness,
                               cano_release_eligibility, cano_render_branch_pin):
                    with self.subTest(module=module.__name__):
                        received.clear()
                        with self.assertRaises(HTTPError) as error:
                            module.urlopen(Request(base+"/start",headers={"Authorization":"Bearer fixture-only"}),timeout=3)
                        self.assertEqual(error.exception.code,302)
                        error.exception.close()
                        self.assertEqual(received,["/start"])
                        with module.urlopen(Request(base+"/direct"),timeout=3) as response:
                            self.assertEqual(response.read(),b"{}")
                        self.assertEqual(received,["/start","/direct"])
            finally:
                server.shutdown()
                worker.join(timeout=5)
