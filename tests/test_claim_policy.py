# -*- coding: utf-8 -*-
import unittest

from health_rumor.claim_policy import aggregate_document_verdict, apply_claim_policy
from health_rumor.claims import Claim, EvidenceSpan
from health_rumor.config import ClaimSettings


def claim(text="高血压不用吃降压药", **overrides):
    values = {
        "id": "cl1",
        "text": text,
        "claim_type": "recommendation",
        "health_topics": ("心脑血管",),
        "stance": "asserting",
        "centrality": 0.9,
        "confidence": 0.8,
    }
    values.update(overrides)
    return Claim(**values)


def span(stance="refutes", strength="direct", fact_id="F002"):
    return EvidenceSpan(
        id="ev1",
        claim_id="cl1",
        source_kind="local_kb",
        provider="local_kb",
        stance=stance,
        strength=strength,
        authority="authoritative",
        priority=100 if strength == "direct" else 40,
        title="高血压需要长期规范用药",
        snippet="高血压通常需要长期规范用药。",
        fact_id=fact_id,
        score=0.8,
        confidence=0.9,
        citation=True,
    )


class ClaimPolicyTest(unittest.TestCase):
    def setUp(self):
        self.settings = ClaimSettings()

    def test_local_direct_conflict_wins(self):
        verdict = apply_claim_policy(
            claim(),
            {"verdict": "可信", "confidence": 0.99, "evidence_ids": []},
            [span()],
            {"strong_rule_signal": True, "promotion": False},
            self.settings,
        )
        self.assertEqual(verdict.label, "谣言")
        self.assertTrue(verdict.local_kb_decisive)
        self.assertEqual(verdict.document_effect, "谣言")
        self.assertEqual(verdict.agreement, "local_overrode_llm")

    def test_local_support_in_debunking_text_is_credible(self):
        verdict = apply_claim_policy(
            claim(stance="debunking"),
            {"verdict": "可信", "confidence": 0.9, "evidence_ids": []},
            [span(stance="supports")],
            {"strong_rule_signal": False, "promotion": False},
            self.settings,
        )
        self.assertEqual(verdict.label, "可信")
        self.assertEqual(verdict.document_effect, "可信")

    def test_question_cannot_become_rumor(self):
        verdict = apply_claim_policy(
            claim(stance="asking"),
            {"verdict": "谣言", "confidence": 0.99, "evidence_ids": []},
            [span()],
            {"strong_rule_signal": True, "promotion": False},
            self.settings,
        )
        self.assertEqual(verdict.label, "存疑")
        self.assertEqual(verdict.document_effect, "存疑")

    def test_model_only_rumor_requires_gate(self):
        model_span = EvidenceSpan(
            id="evm1",
            claim_id="cl1",
            source_kind="model_knowledge",
            provider="model_knowledge",
            stance="refutes",
            strength="secondary",
            authority="secondary",
            priority=20,
            title="模型内部知识（未经核验）",
            snippet="该说法与常见医学共识冲突",
            confidence=0.6,
        )
        passed = apply_claim_policy(
            claim(text="这个偏方可以根治高血压"),
            {"verdict": "谣言", "confidence": 0.9, "evidence_ids": [], "model_knowledge": []},
            [model_span],
            {"strong_rule_signal": False, "promotion": False},
            self.settings,
        )
        self.assertEqual(passed.document_effect, "谣言")
        blocked = apply_claim_policy(
            claim(text="这个偏方比较特别", claim_type="other"),
            {"verdict": "谣言", "confidence": 0.9, "evidence_ids": []},
            [model_span],
            {"strong_rule_signal": False, "promotion": False},
            self.settings,
        )
        self.assertEqual(blocked.document_effect, "存疑")

    def test_model_only_credible_is_capped_to_uncertain(self):
        model_span = EvidenceSpan(
            id="evm1",
            claim_id="cl1",
            source_kind="model_knowledge",
            provider="model_knowledge",
            stance="supports",
            strength="secondary",
            authority="secondary",
            priority=20,
            title="模型内部知识（未经核验）",
            snippet="模型认为该说法基本正确",
            confidence=0.6,
        )
        verdict = apply_claim_policy(
            claim(),
            {"verdict": "可信", "confidence": 0.9, "evidence_ids": []},
            [model_span],
            {"strong_rule_signal": False, "promotion": False},
            self.settings,
        )
        self.assertEqual(verdict.label, "可信")
        self.assertEqual(verdict.document_effect, "存疑")

    def test_aggregate_local_rumor(self):
        c = claim()
        verdict = apply_claim_policy(
            c,
            {"verdict": "谣言", "confidence": 0.9, "evidence_ids": []},
            [span()],
            {"strong_rule_signal": True, "promotion": False},
            self.settings,
        )
        doc = aggregate_document_verdict(
            claims=[c],
            claim_verdicts=[verdict],
            legacy_verdict={"label": "存疑", "source": "rules"},
            health_related=True,
            settings=self.settings,
        )
        self.assertEqual(doc["label"], "谣言")
        self.assertEqual(doc["source"], "claims+local_kb")
        self.assertEqual(doc["evidence_strength"], "authoritative")

    def test_aggregate_non_health(self):
        doc = aggregate_document_verdict(
            claims=[],
            claim_verdicts=[],
            legacy_verdict={"label": "非健康", "source": "rules"},
            health_related=False,
            settings=self.settings,
        )
        self.assertEqual(doc["label"], "非健康")


if __name__ == "__main__":
    unittest.main()
