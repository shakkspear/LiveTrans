"""Claude key management with a loopback API stub and an in-memory Keychain."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import claude_key
import host
from webview import WebView


class MemoryKeychain:
    key = None
    result = "key_unverified"

    def read(self):
        return self.key

    def exists(self):
        return self.key is not None

    def verification(self):
        return self.result

    def save(self, key, verification):
        self.key, self.result = key, verification

    def delete(self):
        self.key = None


class KeyTests(unittest.TestCase):
    candidate = "sk-ant-test-LiveTrans-AB12"

    def serve(self, handler):
        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), handler))
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        return server.server_port

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict("os.environ", {
            "ANTHROPIC_API_KEY": "", "LIVETRANS_CONFIG": str(folder / "config.json"),
            "LIVETRANS_KEYCHAIN_SERVICE": "livetrans-test-v036", "LIVETRANS_KEYCHAIN_ACCOUNT": "test-v036",
        }))
        self.app = host.Host(folder)
        self.app.keychain = MemoryKeychain()
        self.app.port = self.serve(host.make_handler(self.app))
        self.request_count = 0
        self.mock_status = 200
        self.mock_message = ""
        tests = self

        class AnthropicStub(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                tests.request_count += 1
                tests.received = (self.path, self.headers.get("x-api-key"), body)
                if tests.mock_status is None:
                    self.close_connection = True
                    return
                self.send_response(tests.mock_status)
                self.end_headers()
                self.wfile.write(json.dumps({"error": {"message": tests.mock_message}}).encode())

            def log_message(self, *args):
                pass

        mock_port = self.serve(AnthropicStub)
        self.enterContext(patch.object(claude_key.http.client, "HTTPSConnection",
                                      side_effect=lambda _, timeout: HTTPConnection("127.0.0.1", mock_port, timeout=timeout)))

    def request(self, data=None, *, port=None, path="/api/key", headers=None):
        connection = HTTPConnection("127.0.0.1", port or self.app.port, timeout=5)
        self.addCleanup(connection.close)
        headers = {"Content-Type": "application/json", **(headers or {})}
        connection.request("GET" if data is None else "POST", path,
                           body=None if data is None else json.dumps(data), headers=headers)
        with connection.getresponse() as response:
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, json.loads(response.read())

    def verify(self, candidate):
        status, result = self.request({"action": "verify", "key": candidate})
        self.assertEqual(status, 200)
        self.assertNotIn(self.candidate, json.dumps(result))
        return result

    def test_validation_cleans_before_using_shared_haiku_model(self):
        self.assertEqual(self.verify("abc")["verification_key"], "key_format")
        self.assertEqual(self.request_count, 0)
        text = " \n “  sk-ant- test-LiveTrans-\nAB12 ” \t"
        result = self.verify(text)
        self.assertEqual(result["verification_key"], "key_verified")
        self.assertEqual(result["mask"], "sk-ant-…AB12")
        self.assertEqual(self.app.keychain.key, self.candidate)
        path, candidate, body = self.received
        self.assertEqual((path, candidate), ("/v1/messages", self.candidate))
        self.assertEqual((body["model"], body["max_tokens"]), (claude_key.HAIKU_MODEL, 1))
        self.assertEqual(self.request_count, 1)
        self.assertTrue(self.app.has_key())
        self.assertEqual(self.request({"action": "delete"})[1]["mask"], "")
        self.assertFalse(self.app.has_key())

    def test_rejected_key_preserves_existing_entry_and_ignores_raw_error(self):
        self.app.keychain.save("sk-ant-old-key", "key_verified")
        for code, reason, message in [(401, "key_unauthorized", "Invalid key"),
                                      (400, "key_credit", "Credit balance too low"),
                                      (403, "key_permission", "Permission denied"),
                                      (400, "key_verify_failed", "Invalid request"),
                                      (503, "key_verify_failed", "Unavailable")]:
            with self.subTest(code=code, reason=reason):
                self.mock_status, self.mock_message = code, message + " " + self.candidate
                result = self.verify(self.candidate)
                self.assertEqual(result["verification_key"], reason)
                self.assertNotIn("confirmation", result)
                self.assertEqual(self.app.keychain.key, "sk-ant-old-key")

    def test_only_confirmation_saves_after_rate_limit_or_connection_failure(self):
        for code, reason in [(429, "key_rate_limit"), (None, "key_network")]:
            with self.subTest(code=code):
                self.mock_status = code
                result = self.verify(self.candidate)
                self.assertEqual(result["verification_key"], reason)
                self.assertIsNone(self.app.keychain.key)
                self.assertEqual(self.request({"action": "confirm", "confirmation": "wrong"})[0], 400)
                confirm = {"action": "confirm", "confirmation": result["confirmation"]}
                with patch.object(self.app, "session_status", return_value={"running": True, "ended": False}):
                    status, saved = self.request(confirm)
                self.assertEqual(status, 200)
                self.assertEqual(saved["verification_key"], "key_unverified")
                self.assertTrue(saved["next_class"])
                self.assertEqual(self.app.keychain.key, self.candidate)
                self.assertEqual(self.request(confirm)[0], 400)
                self.request({"action": "delete"})

    def test_cancellation_discards_the_pending_key(self):
        self.mock_status = 429
        result = self.verify(self.candidate)
        decision = {"action": "cancel", "confirmation": result["confirmation"]}
        self.assertEqual(self.request(decision)[0], 200)
        self.assertEqual(self.request({**decision, "action": "confirm"})[0], 400)
        self.assertIsNone(self.app.keychain.key)

    def test_local_and_shared_servers_reject_forwarded_key_requests(self):
        root_headers = {"Host": "test.trycloudflare.com", "Cf-Connecting-Ip": "203.0.113.7"}
        for headers in [root_headers, {"Origin": "https://example.invalid"}, {"X-Forwarded-For": "203.0.113.7"}]:
            for data in [None, {"action": "delete"}]:
                self.assertEqual(self.request(data, headers=headers)[0], 403)
        view = WebView(port=0)
        view.port = view.server.server_port
        self.addCleanup(view.server.server_close)
        self.addCleanup(view.server.shutdown)
        self.addCleanup(view.finished.set)
        for path in ["/api/key", f"/s/{view.share_token}/api/key?x=1"]:
            for data in [None, {"action": "delete"}]:
                self.assertEqual(self.request(data, port=view.port, path=path, headers=root_headers)[0], 403)

    def test_keychain_exceptions_do_not_echo_secret(self):
        with patch.object(self.app.keychain, "read", side_effect=RuntimeError(self.candidate)):
            status, result = self.request()
        self.assertEqual((status, result), (500, {"error_key": "operation_failed"}))


if __name__ == "__main__":
    unittest.main()
