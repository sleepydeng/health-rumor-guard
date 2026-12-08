# -*- coding: utf-8 -*-
import unittest

from health_rumor.claims import (
    ClaimLedger,
    heuristic_extract_claims,
    load_topic_catalog,
    normalize_claim_payload,
)


class ClaimsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.topics = load_topic_catalog()

    def test_heuristic_extraction_finds_health_claim(self):
        text = "高血压不用吃降压药，喝偏方就能根治。"
        claims = heuristic_extract_claims(text, topic_catalog=self.topics, max_claims=3)
        self.assertTrue(claims)
        self.assertEqual(claims[0].extraction, "heuristic")
        self.assertIn("高血压", claims[0].text)
        self.assertIn("心脑血管", claims[0].health_topics)

    def test_heuristic_question_stance(self):
        claims = heuristic_extract_claims(
            "降压手表能替代降压药吗？", topic_catalog=self.topics, max_claims=2
        )
        self.assertTrue(claims)
        self.assertEqual(claims[0].stance, "asking")

    def test_normalize_claim_payload(self):
        text = "高血压不用吃降压药，喝偏方就能根治。"
        payload = {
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
                    "confidence": 0.8,
                    "queries": ["高血压 停药", "高血压 偏方"],
                },
                {"text": "高血压不用吃降压药", "claim_type": "other"},
            ]
        }
        claims = normalize_claim_payload(
            payload,
            original_text=text,
            topic_catalog=self.topics,
            max_claims=5,
            max_queries=3,
        )
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].id, "cl1")
        self.assertTrue(claims[0].verbatim)
        self.assertEqual(claims[0].health_topics, ("心脑血管",))
        self.assertEqual(len(claims[0].queries), 2)

    def test_invalid_claim_fields_are_dropped(self):
        payload = {
            "claims": [
                {
                    "text": "测试主张",
                    "claim_type": "invalid",
                    "health_topics": ["不存在的主题"],
                    "stance": "invalid",
                    "centrality": 9,
                    "confidence": -1,
                }
            ]
        }
        claims = normalize_claim_payload(
            payload, original_text="测试主张", topic_catalog=self.topics
        )
        self.assertEqual(claims[0].claim_type, "other")
        self.assertEqual(claims[0].stance, "unclear")
        self.assertEqual(claims[0].health_topics, ())
        self.assertEqual(claims[0].centrality, 1.0)
        self.assertEqual(claims[0].confidence, 0.0)

    def test_ledger_public_shape(self):
        ledger = ClaimLedger(case_id="abc")
        ledger.claims = heuristic_extract_claims(
            "高血压不用吃降压药", topic_catalog=self.topics, max_claims=1
        )
        public = ledger.to_public()
        self.assertEqual(public["version"], "claim-ledger/1.0")
        self.assertTrue(public["request_scoped"])
        self.assertIn("claims", public)
        self.assertNotIn("prompt", public)


if __name__ == "__main__":
    unittest.main()
