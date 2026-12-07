# -*- coding: utf-8 -*-
import unittest

from health_rumor.classifier import RuleClassifier
from health_rumor.taxonomy import load_taxonomy


class ClassifierTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.taxonomy = load_taxonomy()
        cls.classifier = RuleClassifier(cls.taxonomy)

    def classify(self, text, meta=None):
        return self.classifier.classify(text, meta or {})

    def test_ai_celebrity_drug_labels(self):
        text = (
            "李院士团队研发的量子降糖贴，7天停掉降压药和胰岛素，"
            "加微信领体验装，点击下方小黄车购买。"
        )
        meta = {
            "platform": "抖音",
            "account_count": 12,
            "views": 2_000_000,
            "techniques": ["AI换脸", "AIGC短视频/数字人"],
            "declared_audience": ["老年群体", "慢性病患者"],
        }
        dims = self.classify(text, meta)
        self.assertIn("误导就医用药", dims["C2"].label_names)
        self.assertIn("诱导停药换药", dims["C3"].label_names)
        self.assertIn("冒用名人", dims["C4"].label_names)
        self.assertIn("商品带货", dims["C5"].label_names)
        self.assertIn("AI换脸", dims["C6"].label_names)
        self.assertIn("矩阵账号批量分发", dims["C7"].label_names)
        self.assertIn("老年群体", dims["C9"].label_names)
        self.assertIn("延误诊疗停药恶化", dims["C10"].label_names)
        self.assertIn("药品", dims["C11"].label_names)

    def test_credible_health_food_no_exaggeration(self):
        dims = self.classify("保健食品不是药物，不能代替药物治疗疾病。")
        self.assertNotIn("夸大功效", dims["C2"].label_names)
        self.assertIn("保健食品", dims["C11"].label_names)

    def test_patient_mention_is_not_testimonial(self):
        dims = self.classify("高血压患者需要长期规范服药，不要自行停药。")
        self.assertNotIn("患者见证现身说法", dims["C8"].label_names)

    def test_platform_and_technique_metadata(self):
        dims = self.classify("一段普通的短视频", {"platform": "抖音", "techniques": ["AI换脸"]})
        self.assertIn("公域短视频平台", dims["C7"].label_names)
        self.assertIn("AI换脸", dims["C6"].label_names)

    def test_default_labels(self):
        dims = self.classify("今天做了番茄牛腩")
        self.assertIn("无伪装（普通自媒体）", dims["C4"].label_names)
        self.assertIn("无明确牟利", dims["C5"].label_names)


if __name__ == "__main__":
    unittest.main()
