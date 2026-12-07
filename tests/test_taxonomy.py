# -*- coding: utf-8 -*-
import unittest

from health_rumor.taxonomy import load_taxonomy


class TaxonomyTest(unittest.TestCase):
    def setUp(self):
        self.taxonomy = load_taxonomy()

    def test_dimensions_cover_c2_to_c12(self):
        codes = [d.code for d in self.taxonomy.dimensions]
        self.assertEqual(codes, [f"C{i}" for i in range(2, 13)])

    def test_verdict_labels(self):
        self.assertEqual(self.taxonomy.verdict_names, ["谣言", "误导", "存疑", "可信", "非健康"])

    def test_risk_levels(self):
        self.assertEqual([x["label"] for x in self.taxonomy.risk_levels], ["重大", "较大", "一般", "低"])
        self.assertEqual(self.taxonomy.risk_level(100)["label"], "重大")
        self.assertEqual(self.taxonomy.risk_level(49)["label"], "一般")
        self.assertEqual(self.taxonomy.risk_level(0)["label"], "低")

    def test_points_and_meta(self):
        self.assertEqual(self.taxonomy.label_points("C10", "延误诊疗停药恶化"), 24)
        self.assertIn("公域短视频平台", self.taxonomy.platform_labels("抖音"))
        self.assertEqual(self.taxonomy.technique_label("AI换脸"), "AI换脸")

    def test_public_dict_serializable(self):
        import json
        json.dumps(self.taxonomy.public_dict(), ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
