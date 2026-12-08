# -*- coding: utf-8 -*-
import unittest

from health_rumor.claims import Claim
from health_rumor.config import ClaimSettings
from health_rumor.evidence import (
    LocalKBProvider,
    ModelKnowledgeProvider,
    ProviderContext,
    build_providers,
)
from health_rumor.retrieval import KnowledgeBase
from health_rumor.taxonomy import load_taxonomy


class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase()
        cls.taxonomy = load_taxonomy()
        cls.context = ProviderContext(
            taxonomy=cls.taxonomy,
            meta={},
            top_k=3,
            max_evidence=6,
            max_queries=3,
            semantic_min_score=0.25,
            llm_enabled=True,
            model_knowledge_enabled=True,
            rules_context={},
        )

    def test_local_kb_provider_returns_conflict(self):
        claim = Claim(
            id="cl1",
            text="高血压不用吃降压药",
            health_topics=("心脑血管",),
            queries=("高血压 停药",),
        )
        spans = LocalKBProvider(self.kb).retrieve(claim, self.context)
        self.assertTrue(spans)
        self.assertEqual(spans[0].fact_id, "F002")
        self.assertEqual(spans[0].stance, "refutes")
        self.assertEqual(spans[0].strength, "direct")
        self.assertTrue(spans[0].citation)

    def test_model_knowledge_cannot_be_cited(self):
        claim = Claim(id="cl1", text="偏方可以根治高血压")
        spans = ModelKnowledgeProvider.from_notes(
            claim,
            [{"stance": "refutes", "note": "参考 https://fake.example.com 的说法", "confidence": 0.99}],
        )
        self.assertEqual(len(spans), 1)
        self.assertFalse(spans[0].citation)
        self.assertEqual(spans[0].sources, ())
        self.assertNotIn("https://", spans[0].snippet)
        self.assertLessEqual(spans[0].confidence, 0.65)

    def test_build_providers_forces_local_kb(self):
        providers, warnings = build_providers(
            ("model_knowledge",), self.kb, model_knowledge_enabled=True
        )
        self.assertEqual([provider.name for provider in providers], ["local_kb", "model_knowledge"])
        self.assertTrue(warnings)


if __name__ == "__main__":
    unittest.main()
