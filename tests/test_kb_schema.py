# -*- coding: utf-8 -*-
import copy
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from health_rumor.kb_schema import (
    check_guard_corpus,
    load_health_topics,
    validate_fact_dict,
    validate_fact_file,
)
from health_rumor.retrieval import KnowledgeBase
from health_rumor.taxonomy import load_taxonomy


def make_card(fid="F031", **overrides):
    card = {
        "id": fid,
        "title": "蓝莓不能根治近视",
        "topic": ["普通食品"],
        "health_topics": ["儿童与青少年健康"],
        "keywords": ["蓝莓", "近视", "视力", "儿童"],
        "aliases": ["吃蓝莓治近视"],
        "misinfo_patterns": ["蓝莓.{0,6}(根治|治愈).{0,4}近视"],
        "support_patterns": ["蓝莓.{0,6}(不能|无法).{0,4}(根治|治愈).{0,4}近视"],
        "misinfo_examples": ["吃蓝莓能根治近视"],
        "support_examples": ["蓝莓不能根治近视"],
        "fact": "蓝莓不能根治近视。",
        "explanation": "近视一旦发生通常不可逆，蓝莓不能替代规范矫正。",
        "sources": [
            {
                "org": "国家卫生健康委",
                "title": "近视防治指南",
                "url": "http://www.nhc.gov.cn/",
                "year": "2024",
                "source_type": "guideline",
                "accessed": "2026-12-08",
            }
        ],
        "risk_tags": [],
        "updated": "2026-12",
        "status": "active",
        "card_version": 1,
        "reviewed_at": "2026-12-08",
    }
    card.update(overrides)
    return card


class KBSchemaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_health_topics()
        cls.taxonomy = load_taxonomy()
        cls.c11 = cls.taxonomy.valid_labels("C11")
        cls.c10 = cls.taxonomy.valid_labels("C10")
        cls.today = date(2026, 12, 8)

    def validate(self, card):
        return validate_fact_dict(
            card,
            catalog=self.catalog,
            c11_labels=self.c11,
            c10_labels=self.c10,
            today=self.today,
        )

    def errors(self, card):
        return [item.message for item in self.validate(card) if item.level == "error"]

    def test_health_topic_targets_sum_to_200(self):
        self.assertEqual(sum(self.catalog.targets.values()), 200)
        self.assertEqual(len(self.catalog.names), 18)

    def test_valid_new_card_passes(self):
        self.assertEqual(self.errors(make_card()), [])

    def test_bad_c11_topic_rejected(self):
        self.assertTrue(any("C11" in msg for msg in self.errors(make_card(topic=["不存在"]))))

    def test_bad_health_topic_rejected(self):
        self.assertTrue(
            any("health_topics" in msg for msg in self.errors(make_card(health_topics=["不存在"])))
        )

    def test_bad_risk_tag_rejected(self):
        self.assertTrue(
            any("C10" in msg for msg in self.errors(make_card(risk_tags=["不存在"])))
        )

    def test_bad_updated_rejected(self):
        self.assertTrue(any("updated" in msg for msg in self.errors(make_card(updated="2026-13"))))

    def test_bad_status_rejected(self):
        self.assertTrue(any("status" in msg for msg in self.errors(make_card(status="published"))))

    def test_new_card_requires_examples(self):
        card = make_card()
        card.pop("misinfo_examples")
        self.assertTrue(any("misinfo_examples" in msg for msg in self.errors(card)))

    def test_broad_pattern_rejected(self):
        card = make_card(misinfo_patterns=[".*"])
        self.assertTrue(any("通配" in msg or "长度" in msg for msg in self.errors(card)))

    def test_bad_source_url_rejected(self):
        card = copy.deepcopy(make_card())
        card["sources"][0]["url"] = "ftp://example.com"
        self.assertTrue(any("url" in msg for msg in self.errors(card)))

    def test_duplicate_ids_rejected_by_file_validator(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            path.write_text(
                json.dumps(make_card("F031"), ensure_ascii=False) + "\n"
                + json.dumps(make_card("F031", title="另一张卡"), ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            report = validate_fact_file(
                path,
                catalog=self.catalog,
                c11_labels=self.c11,
                c10_labels=self.c10,
                today=self.today,
            )
            self.assertTrue(any("id 重复" in item.message for item in report.issues))

    def test_guard_corpus_detects_broad_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "facts.jsonl"
            card = make_card(
                misinfo_patterns=["隔夜菜.{0,4}致癌"],
                support_patterns=["隔夜菜.{0,4}(不会|不能).{0,4}致癌"],
                misinfo_examples=["隔夜菜致癌"],
                support_examples=["隔夜菜不会致癌"],
            )
            path.write_text(json.dumps(card, ensure_ascii=False) + "\n", encoding="utf-8")
            kb = KnowledgeBase(path)
            issues = check_guard_corpus(
                kb, [{"text": "隔夜菜致癌", "expect": "no_misinfo"}]
            )
            self.assertTrue(any(item.level == "error" for item in issues))


if __name__ == "__main__":
    unittest.main()
