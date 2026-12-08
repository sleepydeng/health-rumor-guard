# -*- coding: utf-8 -*-
import os
os.environ.setdefault("HRG_CLAIM_MODE", "off")
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from health_rumor.config import LLMSettings
from health_rumor.llm import LLMAdvisor, LLMUnavailableError
from health_rumor.pipeline import Analyzer
from health_rumor.taxonomy import load_taxonomy


class MockLLMHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        content = {
            "verdict": "谣言",
            "verdict_confidence": 0.91,
            "dimensions": {"C10": ["延误诊疗停药恶化"]},
            "comment": "大模型复核：内容与规范治疗冲突。",
            "science_card": {"title": "测试标题", "truth": "测试真相", "advice": ["测试建议"]},
        }
        body = json.dumps({"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class LLMTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MockLLMHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.settings = LLMSettings(
            base_url=f"http://127.0.0.1:{cls.port}/v1",
            api_key="",
            model="mock-model",
            timeout=5,
        )

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def test_llm_response_parsed(self):
        advisor = LLMAdvisor(self.settings)
        result = advisor.analyze(
            "高血压不用吃药，喝偏方就能根治",
            {"platform": "抖音"},
            [],
            load_taxonomy(),
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["verdict"], "谣言")
        self.assertEqual(result["dimensions"]["C10"], ["延误诊疗停药恶化"])
        self.assertIn("复核", result["comment"])

    def test_missing_llm_is_rejected(self):
        with self.assertRaises(LLMUnavailableError):
            Analyzer(llm=LLMAdvisor(LLMSettings()), require_llm=True)

    def test_pipeline_merges_llm_when_rules_uncertain(self):
        analyzer = Analyzer(llm=LLMAdvisor(self.settings), require_llm=True)
        result = analyzer.analyze("最近流行量子睡眠仪，据说能改善失眠", {"platform": "小红书"}, use_llm=True)
        self.assertTrue(result["llm"]["used"])
        self.assertEqual(result["llm"]["status"], "ok")
        self.assertEqual(result["llm"]["verdict_suggestion"]["label"], "谣言")
        self.assertIn("复核", result["explanation"]["llm_comment"])
        self.assertIn("延误诊疗停药恶化", [x["label"] for x in result["dimensions"]["C10"]["labels"]])

    def test_llm_labels_do_not_override_clear_rule_verdict(self):
        analyzer = Analyzer(llm=LLMAdvisor(self.settings), require_llm=True)
        result = analyzer.analyze("隔夜菜致癌，千万别吃", {"platform": "微博"}, use_llm=True)
        self.assertEqual(result["verdict"]["label"], "谣言")
        # LLM 建议保留在 llm.dimensions 中，但清晰规则判定下不合并高影响标签
        self.assertIn("C10", result["llm"]["dimensions"])
        self.assertNotIn("延误诊疗停药恶化", [x["label"] for x in result["dimensions"]["C10"]["labels"]])


if __name__ == "__main__":
    unittest.main()
