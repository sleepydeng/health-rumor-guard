# -*- coding: utf-8 -*-
"""轻量级 RAG 检索：BM25（中文字符 n-gram）+ 谣言模式匹配。

设计目标与 HRDE 的“关键词召回 + 向量召回 + 重排”一致，但去掉了
Elasticsearch / Milvus / 嵌入模型依赖，使项目可以零依赖离线运行。
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .config import FACTS_PATH
from .text import (
    is_debunking_sentence,
    is_negated,
    is_question_context,
    normalize_text,
    tokenize,
)


@dataclass
class Fact:
    id: str
    title: str
    topic: list[str]
    keywords: list[str]
    misinfo_patterns: list[str]
    support_patterns: list[str]
    fact: str
    explanation: str
    sources: list[dict]
    risk_tags: list[str]
    updated: str
    search_text: str = ""
    _misinfo_re: list[re.Pattern] = field(default_factory=list, repr=False)
    _support_re: list[re.Pattern] = field(default_factory=list, repr=False)
    token_counts: Counter = field(default_factory=Counter, repr=False)

    @classmethod
    def from_dict(cls, raw: dict) -> "Fact":
        item = cls(
            id=raw["id"],
            title=raw.get("title", ""),
            topic=list(raw.get("topic", [])),
            keywords=list(raw.get("keywords", [])),
            misinfo_patterns=list(raw.get("misinfo_patterns", [])),
            support_patterns=list(raw.get("support_patterns", [])),
            fact=raw.get("fact", ""),
            explanation=raw.get("explanation", ""),
            sources=list(raw.get("sources", [])),
            risk_tags=list(raw.get("risk_tags", [])),
            updated=raw.get("updated", ""),
        )
        item.search_text = " ".join(
            [item.title, " ".join(item.topic), " ".join(item.keywords), item.fact, item.explanation]
        )
        try:
            item._misinfo_re = [re.compile(p) for p in item.misinfo_patterns]
            item._support_re = [re.compile(p) for p in item.support_patterns]
        except re.error as exc:  # pragma: no cover - 数据错误时明确提示
            raise ValueError(f"{item.id} 的正则表达式有误：{exc}") from exc
        weighted = (
            tokenize(item.title) * 2
            + tokenize(" ".join(item.keywords)) * 2
            + tokenize(" ".join(item.topic))
            + tokenize(item.fact)
            + tokenize(item.explanation)
        )
        item.token_counts = Counter(weighted)
        return item

    def to_public(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "topic": self.topic,
            "fact": self.fact,
            "explanation": self.explanation,
            "sources": self.sources,
            "risk_tags": self.risk_tags,
            "updated": self.updated,
        }


@dataclass
class EvidenceHit:
    fact: Fact
    score: float
    bm25: float
    matched_spans: list[str] = field(default_factory=list)
    support_spans: list[str] = field(default_factory=list)

    @property
    def match_type(self) -> str:
        if self.matched_spans:
            return "misinfo"
        if self.support_spans:
            return "support"
        return "topic"

    def to_public(self) -> dict:
        data = self.fact.to_public()
        data.update(
            {
                "score": round(self.score, 4),
                "bm25": round(self.bm25, 4),
                "match_type": self.match_type,
                "matched_spans": self.matched_spans[:5],
                "support_spans": self.support_spans[:5],
            }
        )
        return data


_NEGATED_CLAIM = re.compile(
    r"(不会|不能|无法|不可|并非|不是|没有|并未|未|不得|不应|不宜).{0,4}"
    r"(导致|引发|造成|致癌|治疗|治愈|预防|根治|替代|杀死|饿死)"
)


def _has_negated_claim(text: str) -> bool:
    return bool(_NEGATED_CLAIM.search(text))


def _unique(items: list[str]) -> list[str]:
    seen = set()
    result = []
    for item in items:
        key = item.strip()
        if key and key not in seen:
            seen.add(key)
            result.append(key)
    return result


class KnowledgeBase:
    """28 张事实卡的轻量检索器，可替换为 Elasticsearch / 向量库。"""

    def __init__(self, path: str | Path = FACTS_PATH):
        self.path = Path(path)
        self.facts: list[Fact] = []
        for line_no, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                self.facts.append(Fact.from_dict(json.loads(line)))
            except (KeyError, json.JSONDecodeError) as exc:
                raise ValueError(f"{self.path}:{line_no} 知识卡格式错误：{exc}") from exc
        if not self.facts:
            raise ValueError("知识库为空")
        self._df: Counter = Counter()
        for fact in self.facts:
            for token in set(fact.token_counts):
                self._df[token] += 1
        self._n = len(self.facts)
        self._avgdl = sum(sum(f.token_counts.values()) for f in self.facts) / self._n
        self._idf = {
            token: math.log(1 + (self._n - df + 0.5) / (df + 0.5))
            for token, df in self._df.items()
        }

    def _bm25(self, query_tokens: list[str], fact: Fact) -> float:
        if not query_tokens:
            return 0.0
        dl = sum(fact.token_counts.values()) or 1
        k1, b = 1.2, 0.75
        score = 0.0
        for token in query_tokens:
            tf = fact.token_counts.get(token, 0)
            if not tf:
                continue
            idf = self._idf.get(token, 0.0)
            denom = tf + k1 * (1 - b + b * dl / self._avgdl)
            score += idf * tf * (k1 + 1) / denom
        return score

    @staticmethod
    def _norm_bm25(raw: float) -> float:
        # 将无上界 BM25 压缩到 0-1，便于与其他证据融合
        return raw / (raw + 6.0) if raw > 0 else 0.0

    def _matches(self, text: str, patterns: list[re.Pattern], *, misinfo: bool) -> list[str]:
        spans: list[str] = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                start, end = match.span()
                if is_question_context(text, start, end):
                    continue
                if misinfo and is_negated(text, start):
                    continue
                if misinfo and _has_negated_claim(match.group(0)):
                    continue
                if misinfo and is_debunking_sentence(text, start):
                    continue
                spans.append(match.group(0))
        return _unique(spans)

    def search(self, text: str, top_k: int = 5) -> list[EvidenceHit]:
        text = normalize_text(text)
        tokens = tokenize(text)
        hits: list[EvidenceHit] = []
        for fact in self.facts:
            raw = self._bm25(tokens, fact)
            norm = self._norm_bm25(raw)
            misinfo = self._matches(text, fact._misinfo_re, misinfo=True)
            support = self._matches(text, fact._support_re, misinfo=False)
            pattern_bonus = 0.0
            if misinfo:
                # 命中的谣言模式越长，通常越具体，给一点额外权重
                specificity = min(1.0, max(len(x) for x in misinfo) / 14.0)
                pattern_bonus = 0.28 + 0.10 * min(2, len(misinfo) - 1) + 0.10 * specificity
            elif support:
                pattern_bonus = 0.20
            score = norm + pattern_bonus
            if score <= 0:
                continue
            hits.append(
                EvidenceHit(
                    fact=fact,
                    score=min(1.0, score),
                    bm25=raw,
                    matched_spans=misinfo,
                    support_spans=support,
                )
            )
        hits.sort(key=lambda h: (h.score, h.bm25), reverse=True)
        return hits[:top_k]

    def best_misinfo(self, text: str, top_k: int = 5) -> EvidenceHit | None:
        for hit in self.search(text, top_k=top_k):
            if hit.matched_spans:
                return hit
        return None

    def best_support(self, text: str, top_k: int = 5) -> EvidenceHit | None:
        for hit in self.search(text, top_k=top_k):
            if hit.support_spans:
                return hit
        return None

    def get(self, fact_id: str) -> Fact | None:
        for fact in self.facts:
            if fact.id == fact_id:
                return fact
        return None

    def __len__(self) -> int:
        return len(self.facts)
