# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from pathlib import Path

from health_rumor.retrieval import KnowledgeBase


def make_card(
    fid,
    *,
    title="高血压日常管理",
    keywords=None,
    fact="高血压需要长期规范管理。",
    explanation="测试知识卡。",
    aliases=None,
    misinfo_patterns=None,
    support_patterns=None,
    status="active",
    replaced_by=None,
):
    return {
        "id": fid,
        "title": title,
        "topic": ["药品"],
        "health_topics": ["心脑血管"],
        "keywords": keywords or ["高血压", "降压药", "血压", "健康", "管理"],
        "aliases": aliases or [],
        "misinfo_patterns": misinfo_patterns or [],
        "support_patterns": support_patterns or [],
        "fact": fact,
        "explanation": explanation,
        "sources": [
            {
                "org": "测试机构",
                "title": "测试来源",
                "url": "https://example.com/",
                "year": "2026",
            }
        ],
        "risk_tags": [],
        "updated": "2026-12",
        "status": status,
        "card_version": 1,
        "reviewed_at": "2026-12-08",
        "replaced_by": replaced_by,
    }


class RetrievalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kb = KnowledgeBase()

    def test_knowledge_base_size(self):
        self.assertGreaterEqual(len(self.kb), 30)

    def test_hypertension_rumor(self):
        hit = self.kb.best_misinfo("高血压不用吃降压药，喝偏方茶就能降血压")
        self.assertIsNotNone(hit)
        self.assertIn(hit.fact.id, {"F002", "F017"})

    def test_vaccine_negation_is_not_rumor(self):
        hit = self.kb.best_misinfo("疫苗不会导致自闭症，接种应遵循免疫规划")
        self.assertIsNone(hit)

    def test_vaccine_support(self):
        hit = self.kb.best_support("疫苗不会导致自闭症")
        self.assertIsNotNone(hit)
        self.assertEqual(hit.fact.id, "F011")

    def test_overnight_food_support(self):
        hit = self.kb.best_support("隔夜菜亚硝酸盐通常不高，注意冷藏和加热")
        self.assertIsNotNone(hit)
        self.assertEqual(hit.fact.id, "F008")

    def test_pure_water_rumor(self):
        hit = self.kb.best_misinfo("纯净水有毒，喝了会缺矿物质")
        self.assertIsNotNone(hit)
        self.assertEqual(hit.fact.id, "F030")

    def test_retrieval_top_fact(self):
        hits = self.kb.search("高血压长期服药不能擅自停药", top_k=3)
        self.assertTrue(hits)
        self.assertEqual(hits[0].fact.id, "F002")

    def test_misinfo_pattern_survives_bm25_crowding(self):
        cards = [
            make_card(f"F9{i:02d}", title=f"高血压日常管理{i}")
            for i in range(10)
        ]
        cards.append(
            make_card(
                "F920",
                title="特殊规则卡",
                keywords=["测试"],
                fact="这是一条测试知识。",
                explanation="测试。",
                misinfo_patterns=["高血压不用吃降压药"],
                support_patterns=["高血压需要规范用药"],
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(
                "\n".join(json.dumps(card, ensure_ascii=False) for card in cards) + "\n",
                encoding="utf-8",
            )
            kb = KnowledgeBase(path)
            hits = kb.search("高血压不用吃降压药", top_k=5)
            self.assertIn("F920", [hit.fact.id for hit in hits])
            self.assertEqual(kb.best_misinfo("高血压不用吃降压药").fact.id, "F920")

    def test_support_pattern_survives_bm25_crowding(self):
        cards = [
            make_card(f"F9{i:02d}", title=f"高血压日常管理{i}")
            for i in range(10)
        ]
        cards.append(
            make_card(
                "F920",
                title="特殊规则卡",
                keywords=["测试"],
                fact="这是一条测试知识。",
                explanation="测试。",
                support_patterns=["高血压需要规范用药"],
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(
                "\n".join(json.dumps(card, ensure_ascii=False) for card in cards) + "\n",
                encoding="utf-8",
            )
            kb = KnowledgeBase(path)
            hits = kb.search("高血压需要规范用药", top_k=5)
            self.assertIn("F920", [hit.fact.id for hit in hits])
            self.assertEqual(kb.best_support("高血压需要规范用药").fact.id, "F920")

    def test_status_filtering_and_total_cards(self):
        cards = [
            make_card("F901", status="active"),
            make_card("F902", status="draft"),
            make_card("F903", status="retired", replaced_by="F901"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(
                "\n".join(json.dumps(card, ensure_ascii=False) for card in cards) + "\n",
                encoding="utf-8",
            )
            kb = KnowledgeBase(path)
            self.assertEqual(len(kb), 1)
            self.assertEqual(kb.total_cards, 3)
            self.assertEqual([fact.id for fact in kb.facts], ["F901"])

    def test_duplicate_ids_rejected(self):
        cards = [make_card("F901"), make_card("F901", title="另一张卡")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(
                "\n".join(json.dumps(card, ensure_ascii=False) for card in cards) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                KnowledgeBase(path)

    def test_aliases_contribute_to_bm25(self):
        card = make_card(
            "F901",
            title="眼压升高",
            keywords=["眼压", "就医", "眼科"],
            fact="眼压升高需要就医。",
            explanation="测试。",
            aliases=["青光眼"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(json.dumps(card, ensure_ascii=False) + "\n", encoding="utf-8")
            kb = KnowledgeBase(path)
            hits = kb.search("青光眼", top_k=3)
            self.assertEqual(hits[0].fact.id, "F901")

    def test_public_fact_has_health_metadata(self):
        fact = self.kb.get("F001")
        self.assertIsNotNone(fact)
        self.assertTrue(fact.health_topics)
        self.assertEqual(fact.status, "active")
        self.assertEqual(fact.card_version, 1)
        self.assertTrue(fact.reviewed_at)
        self.assertIn("health_topics", fact.to_public())


if __name__ == "__main__":
    unittest.main()
