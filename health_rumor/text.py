# -*- coding: utf-8 -*-
"""中文文本规范化、分句、分词、否定与辟谣语境识别。"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Iterable

_CJK = r"一-鿿"
_SENT_END = re.compile(r"[。！？!?；;\n]+")
_LATIN_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")

# 明确的“正在辟谣/纠错”提示词。故意不包含泛化的“不能/无法”，
# 避免把“医院不能治好，只有我的偏方行”这类谣言误判为辟谣文。
DEBUNK_CUES: tuple[str, ...] = (
    "谣言", "辟谣", "不实", "误区", "不成立", "没有科学依据", "缺乏证据",
    "没有证据", "谨防", "警惕", "别信", "不要相信", "切勿", "并非如此",
    "不是真的", "不是事实", "并非事实", "不得", "禁止", "夸大", "误传",
    "网传", "传言", "声称", "有人说", "假的", "骗局", "智商税", "伪科学",
    "轻信", "请认准", "不要轻信",
)

PROMO_CUES: tuple[str, ...] = (
    "下单", "加微信", "私信", "领取", "点击", "小黄车", "优惠",
    "特价", "扫码", "进群", "带货", "疗程", "元一盒", "元一瓶", "到店",
    "买二送一", "买三送一", "限时", "抢购", "活动价", "厂家直供",
)

HEALTH_TERMS: tuple[str, ...] = (
    "病", "医院", "医生", "药", "健康", "养生", "保健", "治疗", "症状",
    "癌", "肿瘤", "血压", "血糖", "血脂", "糖尿", "免疫", "疫苗", "病毒",
    "细菌", "抗生素", "手术", "化疗", "放疗", "体检", "过敏", "睡眠",
    "失眠", "护肝", "补肾", "排毒", "衰老", "长寿", "器官", "肝", "肾",
    "胃", "肠", "心脑血管", "中风", "痛风", "近视", "抑郁", "焦虑",
    "孕妇", "产妇", "婴儿", "儿童", "孩子", "老人", "老年", "减肥",
    "瘦身", "美容", "抗衰", "营养", "维生素", "胶原蛋白", "中医", "偏方",
    "干细胞", "电子烟", "辐射", "阿司匹林", "头孢", "阿莫西林", "胰岛素",
    "降压药", "降糖药", "隔夜菜", "亚硝酸盐", "蒲公英", "甲状腺", "结节",
    "心梗", "脑梗", "血管", "脱发", "汞", "中毒", "自闭症", "结石",
    "免疫力", "益生菌", "鱼油", "钙片", "面膜", "护肤", "按摩", "针灸",
    "理疗", "保健食品", "保健品", "营养品", "药酒", "药茶", "食疗",
    "纯净水", "饮用水", "自来水", "水质", "矿物质", "有毒", "毒素",
)

_NEGATORS = ("不", "无", "没", "未", "非", "别", "勿", "禁", "缺乏", "没有", "并非", "无法", "不能", "不可", "不要", "不必", "无需")
_NON_NEGATING = ("不仅", "不但", "不光")


_URL_RE = re.compile(r"https?://[^\s<>]+")


def _restore_chinese_punctuation(text: str) -> str:
    """NFKC 会把中文标点转成半角；这里在不破坏 URL/小数的前提下还原。"""
    text = re.sub(r"(?<!\d),(?!\d)", "，", text)
    text = text.replace("!", "！").replace("?", "？").replace(";", "；")
    text = re.sub(r"(?<=[一-鿿]):(?=[一-鿿])", "：", text)
    text = re.sub(r"\((?=[^)]*[一-鿿])", "（", text)
    text = re.sub(r"(?<=[一-鿿])\)", "）", text)
    return text


def normalize_text(text: str) -> str:
    """全角转半角、去 HTML 标签/零宽字符、还原中文标点、收敛空白。"""
    if not isinstance(text, str):
        text = str(text or "")
    urls: list[str] = []

    def _stash(match: re.Match) -> str:
        urls.append(match.group(0))
        return f"\x00URL{len(urls) - 1}\x00"

    text = _URL_RE.sub(_stash, text)
    text = unicodedata.normalize("NFKC", text)
    text = _restore_chinese_punctuation(text)
    for index, url in enumerate(urls):
        text = text.replace(f"\x00URL{index}\x00", url)
    text = re.sub(r"<[^>]{1,300}>", " ", text)
    text = text.replace("​", "").replace("﻿", "").replace("\xa0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences(text: str) -> list[tuple[int, int]]:
    """返回句子在原文中的 (start, end) 区间。"""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _SENT_END.finditer(text):
        end = match.end()
        if text[start:end].strip():
            spans.append((start, end))
        start = end
    if start < len(text) and text[start:].strip():
        spans.append((start, len(text)))
    return spans


def sentence_at(text: str, pos: int) -> str:
    for start, end in split_sentences(text):
        if start <= pos < end:
            return text[start:end]
    return text


def has_promo(text: str) -> bool:
    return any(cue in text for cue in PROMO_CUES)


def is_debunking_text(text: str) -> bool:
    """是否明显在辟谣/纠错，且没有商业转化意图。"""
    if has_promo(text):
        return False
    return any(cue in text for cue in DEBUNK_CUES)


def is_debunking_sentence(text: str, pos: int) -> bool:
    sentence = sentence_at(text, pos)
    if has_promo(sentence):
        return False
    return any(cue in sentence for cue in DEBUNK_CUES)


def is_negated(text: str, start: int, window: int = 5) -> bool:
    """匹配词前 window 个字符内出现否定词，视为否定语境。"""
    prefix = text[max(0, start - window):start]
    for phrase in _NON_NEGATING:
        if prefix.endswith(phrase):
            return False
    if any(prefix.endswith(neg) for neg in _NEGATORS):
        return True
    # 处理“不能说/不能认为 X”这类否定转述，避免把辟谣表述当成断言。
    return bool(
        re.search(
            r"(不|无|没|未|非|别|勿|禁|缺乏|没有|并非|无法|不能|不可|不要|不必|无需)"
            r"(说|称|讲|认为|觉得|相信|算|叫)$",
            prefix,
        )
    )


def is_question_context(text: str, start: int, end: int, window: int = 4) -> bool:
    """匹配后紧跟问号/“吗/呢”，或前文是“是否/会不会”，视为提问而非断言。"""
    right = text[end:end + window]
    left = text[max(0, start - 6):start]
    if re.match(r"\s*(吗|呢|么|？|\?)", right):
        return True
    if re.search(r"(是否|会不会|能不能|该不该|真的吗)\s*$", left):
        return True
    # 处理“X 是真的吗？”这类问句：问号不在匹配紧邻位置。
    tail = text[end:end + 12]
    return bool(
        re.search(r"(是真的吗|真的吗|对吗|是不是|有没有|管用吗|有效吗)\s*[？?]?\s*$", tail)
    )


def tokenize(text: str) -> list[str]:
    """BM25 用：中文单字+二元组，英文/数字整词。"""
    text = text.lower()
    tokens = _LATIN_WORD.findall(text)
    chars = re.findall(f"[{_CJK}]", text)
    tokens.extend(chars)
    tokens.extend("".join(pair) for pair in zip(chars, chars[1:]))
    # 去掉纯标点/空白产生的重复 token，保留词频
    return [t for t in tokens if t.strip()]


def char_ngrams(text: str, n: int = 2) -> set[str]:
    chars = re.findall(f"[{_CJK}a-z0-9]", text.lower())
    if len(chars) < n:
        return set(chars)
    return {"".join(chars[i:i + n]) for i in range(len(chars) - n + 1)}


def contains_any(text: str, terms: Iterable[str]) -> bool:
    return any(term in text for term in terms)


def is_health_related(text: str) -> bool:
    return any(term in text for term in HEALTH_TERMS)


def short_hash(text: str, length: int = 10) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def clean_for_display(text: str, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", normalize_text(text))
    return text if len(text) <= limit else text[:limit].rstrip() + "…"
