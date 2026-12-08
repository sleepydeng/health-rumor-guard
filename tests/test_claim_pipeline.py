# -*- coding: utf-8 -*-
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from health_rumor.config import ClaimSettings, LLMSettings
from health_rumor.llm import LLMAdvisor
from health_rumor.pipeline import Analyzer


class ClaimHandler(BaseHTTPRequestHandler):
    extraction = {
        "claims": [
            {
                "text": "高血压不用吃降压药",
                "claim_type": "recommendation",
                "entities": ["高血压", "降压药"],
                "health_topics": ["心脑血管"],
                "negated": False,
                "quoted": False,
                "stance": "asserting",
                "centrality": 0.9,
                "confidence": 0.9,
                "queries": ["高血压 停药"],
            }
        ]
    }
    verification = {
        "claims": [
            {
                "claim_id": "cl1",
                "verdict": "谣言",
                "confidence": 0.9,
                "evidence_ids": [],
                "model_knowledge": [],
                "reasoning": "与规范治疗冲突",
            }
        ],
        "dimensions": {"C10": ["延误诊疗停药恶化"]},
    }

    def _payload(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_POST(self):  # noqa: N802
        payload = self._payload()
        system = ""
        for message in payload.get("messages", []):
            if message.get("role") == "system":
                system = str(message.get("content", ""))
                break
        content = self.extraction if "TASK=CLAIM_EXTRACTION" in system else self.verification
        body = json.dumps(
            {
                "choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
            }
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


class ModelOnlyHandler(ClaimHandler):
    extraction = {
        "claims": [
            {
                "text": "量子鞋垫能根治近视",
                "claim_type": "recommendation",
                "entities": ["量子鞋垫", "近视"],
                "health_topics": ["儿童与青少年健康"],
                "negated": False,
                "quoted": False,
                "stance": "asserting",
                "centrality": 0.9,
                "confidence": 0.9,
                "queries": ["量子鞋垫 近视"],
            }
        ]
    }
    verification = {
        "claims": [
            {
                "claim_id": "cl1",
                "verdict": "谣言",
                "confidence": 0.9,
                "evidence_ids": [],
                "model_knowledge": [
                    {"stance": "refutes", "note": "近视不可根治，该说法与眼科共识冲突", "confidence": 0.8}
                ],
                "reasoning": "本地无直接证据，模型知识提示失实",
            }
        ]
    }


def make_server(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


class ClaimPipelineTest(unittest.TestCase):
    def _analyzer(self, handler):
        server, thread = make_server(handler)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        settings = LLMSettings(
            base_url=f"http://127.0.0.1:{server.server_address[1]}/v1",
            model="mock-model",
            timeout=5,
        )
        return Analyzer(
            llm=LLMAdvisor(settings),
            require_llm=True,
            claim_settings=ClaimSettings(mode="claims"),
        )

    def test_local_evidence_wins(self):
        analyzer = self._analyzer(ClaimHandler)
        result = analyzer.analyze(
            "高血压不用吃降压药，喝偏方就能根治",
            {"platform": "抖音"},
            mode="claims",
        )
        self.assertEqual(result["meta"]["pipeline"], "claims")
        self.assertEqual(result["verdict"]["label"], "谣言")
        self.assertEqual(result["verdict"]["source"], "claims+local_kb")
        self.assertEqual(result["verdict"]["evidence_strength"], "authoritative")
        self.assertEqual(result["llm"]["calls"], 2)
        self.assertIn("claim_ledger", result)
        self.assertTrue(result["claim_ledger"]["claim_verdicts"])

    def test_model_knowledge_is_secondary_and_capped(self):
        analyzer = self._analyzer(ModelOnlyHandler)
        result = analyzer.analyze(
            "量子鞋垫能根治近视",
            {"platform": "小红书"},
            mode="claims",
        )
        self.assertEqual(result["verdict"]["label"], "谣言")
        self.assertEqual(result["verdict"]["source"], "claims+model_knowledge")
        self.assertEqual(result["verdict"]["evidence_strength"], "secondary")
        self.assertLessEqual(result["risk"]["score"], 69)
        self.assertTrue(result["claim_ledger"]["notices"])


if __name__ == "__main__":
    unittest.main()
