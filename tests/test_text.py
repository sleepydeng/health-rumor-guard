# -*- coding: utf-8 -*-
import unittest

from health_rumor.text import (
    is_debunking_sentence,
    is_health_related,
    is_negated,
    normalize_text,
    split_sentences,
)


class TextTest(unittest.TestCase):
    def test_normalize_restores_chinese_punctuation(self):
        text = normalize_text("高血压,不要停药!真的吗?")
        self.assertIn("，", text)
        self.assertIn("！", text)
        self.assertIn("？", text)

    def test_normalize_keeps_url(self):
        text = normalize_text("参考 https://example.com/a?b=1,2 的解释")
        self.assertIn("https://example.com/a?b=1,2", text)

    def test_split_sentences(self):
        spans = split_sentences("第一句。第二句！第三句？")
        self.assertEqual(len(spans), 3)

    def test_negation(self):
        text = "糖尿病无法根治"
        start = text.index("根治")
        self.assertTrue(is_negated(text, start))

    def test_debunking_sentence(self):
        text = "隔夜菜致癌是谣言，不必恐慌。"
        self.assertTrue(is_debunking_sentence(text, text.index("致癌")))

    def test_health_relevance(self):
        self.assertTrue(is_health_related("阿司匹林能预防心梗吗"))
        self.assertTrue(is_health_related("隔夜菜亚硝酸盐"))
        self.assertFalse(is_health_related("今天做了番茄牛腩"))
        self.assertFalse(is_health_related("周末去爬山带好水"))


if __name__ == "__main__":
    unittest.main()
