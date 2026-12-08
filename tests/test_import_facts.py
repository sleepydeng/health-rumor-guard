# -*- coding: utf-8 -*-
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "data" / "knowledge" / "facts.jsonl"
SCRIPT = ROOT / "scripts" / "import_facts.py"


def new_card(fid="F031", **overrides):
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


class ImportFactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.facts = self.root / "facts.jsonl"
        shutil.copyfile(FACTS, self.facts)
        self.batch = self.root / "batch.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def run_import(self, *extra):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--facts",
                str(self.facts),
                "--batch",
                str(self.batch),
                *extra,
            ],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def test_dry_run_then_import(self):
        self.batch.write_text(json.dumps(new_card("F901"), ensure_ascii=False) + "\n", encoding="utf-8")
        before = len(self.facts.read_text(encoding="utf-8").splitlines())
        dry = self.run_import("--expect-range", "901-901", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertEqual(len(self.facts.read_text(encoding="utf-8").splitlines()), before)
        result = self.run_import("--expect-range", "901-901")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.facts.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), before + 1)
        self.assertIn('"F901"', lines[-1])
        again = self.run_import("--expect-range", "901-901")
        self.assertNotEqual(again.returncode, 0)

    def test_duplicate_existing_id_rejected(self):
        self.batch.write_text(json.dumps(new_card("F001"), ensure_ascii=False) + "\n", encoding="utf-8")
        before = self.facts.read_text(encoding="utf-8")
        result = self.run_import("--expect-range", "1-80")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.facts.read_text(encoding="utf-8"), before)

    def test_out_of_range_rejected(self):
        self.batch.write_text(json.dumps(new_card("F999"), ensure_ascii=False) + "\n", encoding="utf-8")
        result = self.run_import("--expect-range", "31-80")
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
