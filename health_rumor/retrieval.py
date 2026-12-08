# -*- coding: utf-8 -*-
"""轻量级 RAG 检索：BM25（中文字符 n-gram）+ 谣言模式匹配。

设计目标与 HRDE 的“关键词召回 + 向量召回 + 重排”一致，但去掉了
Elasticsearch / Milvus / 嵌入模型依赖，使项目可以零依赖离线运行。
"""
from __future__ import annotations

import hashlib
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


_VALID_STATUSES = {"active", "draft", "retired"}


def _str_list(raw: dict, key: str, fid: str) -> list[str]:
    value = raw.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise ValueError(f"{fid}: 字段 {key} 必须是字符串列表")
    return value


def _dict_list(raw: dict, key: str, fid: str) -> list[dict]:
    value = raw.get(key, [])
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise ValueError(f"{fid}: 字段 {key} 必须是对象列表")
    return value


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
    health_topics: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    status: str = "active"
    card_version: int = 1
    reviewed_at: str = ""
    replaced_by: str | None = None
    misinfo_examples: list[str] = field(default_factory=list)
    support_examples: list[str] = field(default_factory=list)
    search_text: str = ""
    _misinfo_re: list[re.Pattern] = field(default_factory=list, repr=False)
    _support_re: list[re.Pattern] = field(default_factory=list, repr=False)
    token_counts: Counter = field(default_factory=Counter, repr=False)

    @classmethod
    def from_dict(cls, raw: dict) -> "Fact":
        fid = str(raw.get("id", "") or "")
        if not fid:
            raise ValueError("知识卡缺少 id")
        status = str(raw.get("status", "active") or "active")
        if status not in _VALID_STATUSES:
            raise ValueError(f"{fid}: status 非法：{status}")
        card_version = raw.get("card_version", 1)
        if isinstance(card_version, bool) or not isinstance(card_version, int) or card_version < 1:
            raise ValueError(f"{fid}: card_version 必须是正整数")
        replaced_by = raw.get("replaced_by")
        if replaced_by is not None and not isinstance(replaced_by, str):
            raise ValueError(f"{fid}: replaced_by 必须是字符串或 null")
        item = cls(
            id=fid,
            title=str(raw.get("title", "") or ""),
            topic=_str_list(raw, "topic", fid),
            keywords=_str_list(raw, "keywords", fid),
            misinfo_patterns=_str_list(raw, "misinfo_patterns", fid),
            support_patterns=_str_list(raw, "support_patterns", fid),
            fact=str(raw.get("fact", "") or ""),
            explanation=str(raw.get("explanation", "") or ""),
            sources=_dict_list(raw, "sources", fid),
            risk_tags=_str_list(raw, "risk_tags", fid),
            updated=str(raw.get("updated", "") or ""),
            health_topics=_str_list(raw, "health_topics", fid),
            aliases=_str_list(raw, "aliases", fid),
            status=status,
            card_version=card_version,
            reviewed_at=str(raw.get("reviewed_at", "") or ""),
            replaced_by=replaced_by,
            misinfo_examples=_str_list(raw, "misinfo_examples", fid),
            support_examples=_str_list(raw, "support_examples", fid),
        )
        item.search_text = " ".join(
            [
                item.title,
                " ".join(item.topic),
                " ".join(item.keywords),
                " ".join(item.aliases),
                item.fact,
                item.explanation,
            ]
        )
        try:
            item._misinfo_re = [re.compile(p) for p in item.misinfo_patterns]
            item._support_re = [re.compile(p) for p in item.support_patterns]
        except re.error as exc:  # pragma: no cover - 数据错误时明确提示
            raise ValueError(f"{item.id} 的正则表达式有误：{exc}") from exc
        weighted = (
            tokenize(item.title) * 2
            + tokenize(" ".join(item.keywords)) * 2
            + tokenize(" ".join(item.aliases)) * 2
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
            "health_topics": self.health_topics,
            "fact": self.fact,
            "explanation": self.explanation,
            "sources": self.sources,
            "risk_tags": self.risk_tags,
            "updated": self.updated,
            "status": self.status,
            "card_version": self.card_version,
            "reviewed_at": self.reviewed_at,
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
    r"(不会|不能|无法|不可|并非|不是|没有|并未|未|不得|不应|不宜|不必|无需).{0,8}"
    r"(导致|引发|造成|致癌|治疗|治愈|预防|根治|替代|杀死|饿死|伤肾|伤肝|伤身|有毒|有害|致病|扩散|转移|传染|畸形|流产|死亡|含|使用|服用|喂养|滋养|加速|促进|停|停药|停用|减量|禁糖)"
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
    """知识卡的轻量检索器，可替换为 Elasticsearch / 向量库。"""

    def __init__(self, path: str | Path = FACTS_PATH):
        self.path = Path(path)
        raw_bytes = self.path.read_bytes()
        self.fingerprint = hashlib.sha256(raw_bytes).hexdigest()[:12]
        self.total_cards = 0
        self.facts: list[Fact] = []
        seen_ids: set[str] = set()
        for line_no, line in enumerate(raw_bytes.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue
            self.total_cards += 1
            try:
                fact = Fact.from_dict(json.loads(line))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"{self.path}:{line_no} 知识卡格式错误：{exc}") from exc
            if fact.id in seen_ids:
                raise ValueError(f"{self.path}:{line_no} 知识卡 id 重复：{fact.id}")
            seen_ids.add(fact.id)
            if fact.status == "active":
                self.facts.append(fact)
        if not self.facts:
            raise ValueError("知识库没有 active 知识卡")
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
        hits.sort(key=lambda h: (-h.score, -h.bm25, h.fact.id))
        return self._select_hits(hits, top_k)

    @staticmethod
    def _select_hits(hits: list[EvidenceHit], top_k: int) -> list[EvidenceHit]:
        """在有限 top_k 内保留最佳谣言/支持命中，避免被 BM25 主题命中挤出。"""
        if top_k <= 0 or not hits:
            return []
        ordered = sorted(hits, key=lambda h: (-h.score, -h.bm25, h.fact.id))
        reserved: list[EvidenceHit] = []
        best_misinfo = next((h for h in ordered if h.matched_spans), None)
        best_support = next(
            (h for h in ordered if h.support_spans and not h.matched_spans), None
        )
        if best_misinfo is not None:
            reserved.append(best_misinfo)
        if best_support is not None and len(reserved) < top_k:
            reserved.append(best_support)
        reserved_ids = {id(h) for h in reserved}
        rest = [
            h for h in ordered if id(h) not in reserved_ids
        ][: max(0, top_k - len(reserved))]
        selected = reserved + rest
        selected.sort(key=lambda h: (-h.score, -h.bm25, h.fact.id))
        return selected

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
