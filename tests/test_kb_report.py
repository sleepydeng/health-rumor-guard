# -*- coding: utf-8 -*-
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.kb_report import build_report, to_markdown


def card(fid, *, topic, status="active", pattern=None, replaced_by=None):
    return {
        "id": fid,
        "title": f"{topic}知识卡{fid}",
        "topic": ["药品"],
        "health_topics": [topic],
        "keywords": ["测试", "知识", fid],
        "aliases": [],
        "misinfo_patterns": [pattern or f"{fid}.{{0,4}}错误说法"],
        "support_patterns": [f"{fid}.{{0,4}}(不能|不会).{{0,4}}错误说法"],
        "misinfo_examples": [f"{fid}错误说法"],
        "support_examples": [f"{fid}不会错误说法"],
        "fact": f"{fid} 测试事实。",
        "explanation": "测试解释。",
        "sources": [
            {
                "org": "国家卫生健康委",
                "title": "测试指南",
                "url": "http://www.nhc.gov.cn/",
                "year": "2024",
                "source_type": "guideline",
                "accessed": "2026-12-08",
            }
        ],
        "risk_tags": [],
        "updated": "2026-12",
        "status": status,
        "card_version": 1,
        "reviewed_at": "2026-12-08",
        "replaced_by": replaced_by,
    }


class KBReportTest(unittest.TestCase):
    def test_build_report_counts_and_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            facts = root / "facts.jsonl"
            rows = [
                card("F001", topic="心脑血管"),
                card("F002", topic="肿瘤防治"),
                card("F003", topic="内分泌与代谢", status="draft"),
                card("F004", topic="内分泌与代谢", status="retired", replaced_by="F001"),
            ]
            facts.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
                encoding="utf-8",
            )
            eval_dir = root / "eval"
            eval_dir.mkdir()
            report = build_report(
                facts, eval_dir, today=date(2026, 12, 8), stale_months=18
            )
            self.assertEqual(report["total"], 4)
            self.assertEqual(report["active"], 2)
            self.assertEqual(report["draft"], 1)
            self.assertEqual(report["retired"], 1)
            self.assertEqual(report["primary_counts"]["心脑血管"], 1)
            self.assertEqual(report["gaps"]["心脑血管"], 17)
            self.assertEqual(len(report["fingerprint"]), 12)
            markdown = to_markdown(report)
            self.assertIn("| 心脑血管 | 1 | 18 | 17 |", markdown)
            self.assertIn("KB fingerprint", markdown)


if __name__ == "__main__":
    unittest.main()
