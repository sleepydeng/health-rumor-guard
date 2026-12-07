# -*- coding: utf-8 -*-
import unittest

from health_rumor.retrieval import KnowledgeBase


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


if __name__ == "__main__":
    unittest.main()
