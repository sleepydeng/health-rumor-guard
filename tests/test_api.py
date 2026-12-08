# -*- coding: utf-8 -*-
import os
os.environ.setdefault("HRG_CLAIM_MODE", "off")
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from urllib.parse import quote

os.environ["HRG_ALLOW_DEGRADED"] = "1"
# 保证测试不依赖本机 .env 中的真实模型
os.environ["HRG_LLM_BASE_URL"] = ""
os.environ["HRG_LLM_MODEL"] = ""
os.environ["HRG_LLM_API_KEY"] = ""

from health_rumor.api import make_server
from health_rumor.pipeline import get_analyzer


class APITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_analyzer.cache_clear()
        os.environ["HRG_ALLOW_DEGRADED"] = "1"
        os.environ["HRG_LLM_BASE_URL"] = ""
        os.environ["HRG_LLM_MODEL"] = ""
        cls.server = make_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def get_json(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def post_json(self, path, payload):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_health(self):
        status, data = self.get_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertFalse(data["llm_required"])
        self.assertFalse(data["llm_enabled"])
        self.assertGreaterEqual(data["knowledge_facts"], 30)
        self.assertIn("knowledge_version", data)
        self.assertGreaterEqual(data["knowledge_total_cards"], data["knowledge_facts"])
        self.assertIn("pipeline", data)
        self.assertIn("claim_mode", data)
        self.assertIn("claim_available", data)

    def test_index_page(self):
        with urllib.request.urlopen(self.base + "/", timeout=10) as response:
            html = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn("康谣智鉴", html)

    def test_taxonomy(self):
        _, data = self.get_json("/api/taxonomy")
        self.assertEqual(len(data["dimensions"]), 11)
        self.assertEqual(data["verdict"]["code"], "C1")

    def test_analyze(self):
        status, data = self.post_json(
            "/api/analyze",
            {"text": "隔夜菜致癌，千万别吃！", "meta": {"platform": "微博", "views": 300000}},
        )
        self.assertEqual(status, 200)
        self.assertIn(data["verdict"]["label"], {"谣言", "误导"})
        self.assertGreater(data["risk"]["score"], 0)
        self.assertTrue(data["science_card"]["markdown"])

    def test_empty_text_is_400(self):
        request = urllib.request.Request(
            self.base + "/api/analyze",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as context:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(context.exception.code, 400)

    def test_samples(self):
        _, data = self.get_json("/api/samples")
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 10)

    def test_knowledge_health_topic_filter(self):
        _, data = self.get_json(
            "/api/knowledge?health_topic=" + quote("心脑血管") + "&limit=20"
        )
        self.assertEqual(data["health_topic"], "心脑血管")
        self.assertTrue(data["results"])
        for item in data["results"]:
            self.assertIn("心脑血管", item["health_topics"])

    def test_path_traversal_rejected(self):
        try:
            with urllib.request.urlopen(self.base + "/static/../app.py", timeout=10) as response:
                self.assertNotEqual(response.status, 200)
        except urllib.error.HTTPError as error:
            self.assertIn(error.code, {400, 403, 404})


if __name__ == "__main__":
    unittest.main()
