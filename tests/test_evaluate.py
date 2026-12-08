# -*- coding: utf-8 -*-
import os
os.environ.setdefault("HRG_CLAIM_MODE", "off")
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate import evaluate, load_cases  # noqa: E402
from health_rumor.config import LLMSettings  # noqa: E402
from health_rumor.llm import LLMAdvisor  # noqa: E402
from health_rumor.pipeline import Analyzer  # noqa: E402


class EvaluateReportTest(unittest.TestCase):
    def test_report_includes_kb_and_dataset_metadata(self):
        path = ROOT / "data" / "eval" / "eval_set.jsonl"
        cases = load_cases(path)[:3]
        analyzer = Analyzer(llm=LLMAdvisor(LLMSettings()), require_llm=False)
        report = evaluate(cases, analyzer, use_llm=False, dataset_path=path)
        self.assertEqual(report["knowledge_base"]["active_cards"], len(analyzer.kb))
        self.assertEqual(len(report["knowledge_base"]["fingerprint"]), 12)
        self.assertEqual(len(report["dataset"]["fingerprint"]), 12)
        self.assertIn("hit_at_5", report["retrieval"])
        self.assertIn("cards_by_primary_topic", report["coverage"])
        self.assertIn("claim_metrics", report)
        self.assertIn("safety", report)
        self.assertIn("pipeline_counts", report)
        self.assertEqual(report["dataset"]["case_count"], 3)


if __name__ == "__main__":
    unittest.main()
