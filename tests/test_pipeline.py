# -*- coding: utf-8 -*-
import os
os.environ.setdefault("HRG_CLAIM_MODE", "off")
import unittest

from health_rumor.config import LLMSettings
from health_rumor.llm import LLMAdvisor
from health_rumor.pipeline import Analyzer


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 强制关闭大模型，保证测试离线、可重复
        cls.analyzer = Analyzer(llm=LLMAdvisor(LLMSettings()), require_llm=False)

    def test_high_risk_ai_celebrity_case(self):
        text = (
            "李院士团队研发的量子降糖贴，7天停掉降压药和胰岛素！"
            "我爸用了三个月，血糖从18降到5.8。原价1980，今天直播间398，"
            "买三送一，加微信领体验装，点击下方小黄车。"
        )
        meta = {
            "platform": "抖音",
            "account_count": 12,
            "views": 2_300_000,
            "techniques": ["AI换脸", "AIGC短视频/数字人"],
            "declared_audience": ["老年群体", "慢性病患者"],
        }
        result = self.analyzer.analyze(text, meta, use_llm=False)
        self.assertEqual(result["verdict"]["label"], "谣言")
        self.assertEqual(result["risk"]["level"], "重大")
        self.assertGreaterEqual(result["risk"]["score"], 75)
        self.assertIn("公安", [x["short"] for x in result["routing"]])
        self.assertIn("网信", [x["short"] for x in result["routing"]])
        self.assertTrue(result["actions"])
        self.assertIn("谣言", result["science_card"]["markdown"] + result["science_card"]["title"])
        self.assertNotIn("《《", result["science_card"]["markdown"])
        self.assertEqual(len(result["case_id"]), 12)

    def test_credible_case_low_risk(self):
        text = "高血压患者需要长期规范服药，不要自行停药，血压正常是药物控制的结果，调整用药请遵医嘱。"
        result = self.analyzer.analyze(text, {"platform": "微信公众号"}, use_llm=False)
        self.assertEqual(result["verdict"]["label"], "可信")
        self.assertLessEqual(result["risk"]["score"], 24)
        self.assertEqual(result["routing"], [])

    def test_pure_water_rumor_not_non_health(self):
        result = self.analyzer.analyze("纯净水有毒，喝了会中毒", {"platform": "微信群"}, use_llm=False)
        self.assertEqual(result["verdict"]["label"], "谣言")
        self.assertEqual(result["risk"]["level"], "一般")
        self.assertIn("F030", [x["id"] for x in result["evidence"]["matched"]])

    def test_non_health_case(self):
        result = self.analyzer.analyze("今天做了个番茄牛腩，炖了两个小时，真香。", {}, use_llm=False)
        self.assertEqual(result["verdict"]["label"], "非健康")
        self.assertLessEqual(result["risk"]["score"], 10)

    def test_output_contract(self):
        result = self.analyzer.analyze("隔夜菜致癌，千万别吃！", {"platform": "微博", "views": 300000}, use_llm=False)
        for key in ("case_id", "verdict", "risk", "dimensions", "evidence", "routing", "actions", "science_card", "meta"):
            self.assertIn(key, result)
        self.assertIn("C12", result["dimensions"])
        self.assertIn("disclaimer", result["meta"])
        self.assertIn("knowledge_version", result["meta"])
        self.assertIn("knowledge_total_cards", result["meta"])
        for adjustment in result["risk"]["adjustments"]:
            self.assertIn("effective", adjustment)

    def test_batch(self):
        items = [
            {"text": "高血压不用吃药，拍打就能降压。"},
            {"text": "高血压需要长期规范服药。"},
        ]
        results = self.analyzer.analyze_batch(items, use_llm=False)
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
