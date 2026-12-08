# -*- coding: utf-8 -*-
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from health_rumor.config import LLMSettings
from health_rumor.llm_client import LLMClient, LLMError


class MockHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps(
            {
                "model": "mock-model",
                "choices": [
                    {"message": {"content": "```json\n{\"claims\": [], \"ok\": true}\n```"}}
                ],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class ErrorHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = b"error"
        self.send_response(500)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class LLMClientTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.settings = LLMSettings(
            base_url=f"http://127.0.0.1:{cls.port}/v1",
            model="mock-model",
            timeout=5,
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_chat_json_and_usage(self):
        client = LLMClient(self.settings)
        data, response = client.chat_json(
            [{"role": "user", "content": "{}"}],
            max_tokens=100,
        )
        self.assertTrue(data["ok"])
        self.assertEqual(response.usage["total_tokens"], 7)
        self.assertEqual(response.model, "mock-model")

    def test_extract_json_repairs_trailing_comma(self):
        data = LLMClient.extract_json('prefix {"a": 1,} suffix')
        self.assertEqual(data, {"a": 1})

    def test_http_error_becomes_llm_error(self):
        error_server = ThreadingHTTPServer(("127.0.0.1", 0), ErrorHandler)
        port = error_server.server_address[1]
        thread = threading.Thread(target=error_server.serve_forever, daemon=True)
        thread.start()
        try:
            client = LLMClient(
                LLMSettings(
                    base_url=f"http://127.0.0.1:{port}/v1",
                    model="mock-model",
                    timeout=5,
                )
            )
            with self.assertRaises(LLMError):
                client.chat([{"role": "user", "content": "{}"}])
        finally:
            error_server.shutdown()
            error_server.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
