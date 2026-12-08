# -*- coding: utf-8 -*-
"""Request-scoped claim/evidence data model and fallback extraction."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .text import (
    clean_for_display,
    has_promo,
    is_debunking_sentence,
    is_health_related,
    is_question_context,
    normalize_text,
    split_sentences,
)

CLAIM_TYPES = frozenset(
    {
        "efficacy",
        "safety_harm",
        "causal",
        "recommendation",
        "testimonial",
        "promotion",
        "question",
        "debunking",
        "other",
    }
)
CLAIM_STANCES = frozenset({"asserting", "debunking", "asking", "reported", "unclear"})
SOURCE_KINDS = frozenset({"local_kb", "model_knowledge", "rules", "metadata", "web_search"})
EVIDENCE_STRENGTHS = frozenset({"direct", "semantic", "weak", "secondary", "context"})
AUTHORITY_TIERS = frozenset({"authoritative", "secondary", "external", "inferred"})
EVIDENCE_STANCES = frozenset({"supports", "refutes", "neutral", "context", "insufficient"})
VERDICT_LABELS = ("谣言", "误导", "存疑", "可信", "非健康")

_STRONG_CUES = (
    "根治",
    "治愈",
    "断根",
    "治好",
    "抗癌",
    "防癌",
    "致癌",
    "有毒",
    "中毒",
    "停药",
    "停掉",
    "替代",
    "不用",
    "只要",
    "就能",
    "百分百",
    "彻底",
    "立刻",
    "马上",
    "千万别",
    "上瘾",
    "排毒",
    "包治",
    "神药",
    "偏方",
    "烧坏",
    "变傻",
    "失明",
    "烂脚",
)
_REPORTED_CUES = ("网传", "有人说", "听说", "据说", "声称", "传言", "据报道", "转述")
_NEGATED_CLAIM = re.compile(
    r"(不会|不能|无法|不可|并非|不是|不等于|没有|并未|未|不得|不应|不宜|不必|无需).{0,8}"
    r"(导致|引发|造成|致癌|治疗|治愈|预防|根治|替代|杀死|饿死|伤肾|伤肝|伤身|有毒|有害|致病|扩散|转移|传染|畸形|流产|死亡|含|使用|服用|喂养|滋养|加速|促进|停|停药|停用|减量|禁糖)"
)
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _clean(value: str, limit: int) -> str:
    value = _CONTROL_RE.sub(" ", str(value or ""))
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit]


def sanitize_snippet(value: str, limit: int = 300) -> str:
    value = _URL_RE.sub("[链接已移除]", str(value or ""))
    return _clean(value, limit)


def has_negated_claim(text: str) -> bool:
    return bool(_NEGATED_CLAIM.search(normalize_text(text)))


@dataclass(frozen=True)
class Claim:
    id: str
    text: str
    claim_type: str = "other"
    entities: tuple[str, ...] = ()
    health_topics: tuple[str, ...] = ()
    negated: bool = False
    quoted: bool = False
    stance: str = "asserting"
    centrality: float = 0.5
    confidence: float = 0.5
    queries: tuple[str, ...] = ()
    extraction: str = "llm"
    verbatim: bool = True
    source_start: int | None = None
    source_end: int | None = None

    def to_public(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "claim_type": self.claim_type,
            "entities": list(self.entities),
            "health_topics": list(self.health_topics),
            "negated": self.negated,
            "quoted": self.quoted,
            "stance": self.stance,
            "centrality": round(self.centrality, 3),
            "confidence": round(self.confidence, 3),
            "queries": list(self.queries),
            "extraction": self.extraction,
            "verbatim": self.verbatim,
        }


@dataclass
class EvidenceSpan:
    id: str
    claim_id: str | None
    source_kind: str
    provider: str
    stance: str
    strength: str
    authority: str
    priority: int
    title: str = ""
    snippet: str = ""
    fact_id: str | None = None
    matched_spans: tuple[str, ...] = ()
    support_spans: tuple[str, ...] = ()
    query: str = ""
    score: float = 0.0
    confidence: float = 0.0
    citation: bool = False
    sources: tuple[dict, ...] = ()
    reasoning: str = ""
    rank: int = 0
    semantic: bool = False

    def to_public(self) -> dict:
        return {
            "id": self.id,
            "claim_id": self.claim_id,
            "source_kind": self.source_kind,
            "provider": self.provider,
            "stance": self.stance,
            "strength": self.strength,
            "authority": self.authority,
            "priority": self.priority,
            "title": self.title,
            "snippet": self.snippet,
            "fact_id": self.fact_id,
            "matched_spans": list(self.matched_spans),
            "support_spans": list(self.support_spans),
            "query": self.query,
            "score": round(self.score, 4),
            "confidence": round(self.confidence, 3),
            "citation": self.citation,
            "sources": list(self.sources) if self.citation else [],
            "reasoning": self.reasoning,
            "rank": self.rank,
            "semantic": self.semantic,
        }


@dataclass
class ClaimEvidence:
    claim_id: str
    queries: tuple[str, ...] = ()
    spans: list[EvidenceSpan] = field(default_factory=list)

    def to_public(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "queries": list(self.queries),
            "spans": [span.to_public() for span in self.spans],
        }


@dataclass(frozen=True)
class ClaimVerdict:
    claim_id: str
    label: str
    confidence: float
    primary_source: str
    evidence_ids: tuple[str, ...] = ()
    local_evidence_ids: tuple[str, ...] = ()
    model_evidence_ids: tuple[str, ...] = ()
    reasoning: str = ""
    policy: str = "unresolved"
    local_kb_decisive: bool = False
    model_knowledge_used: bool = False
    agreement: str = "unresolved"
    document_effect: str = "存疑"

    def to_public(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "label": self.label,
            "confidence": round(self.confidence, 3),
            "primary_source": self.primary_source,
            "evidence_ids": list(self.evidence_ids),
            "local_evidence_ids": list(self.local_evidence_ids),
            "model_evidence_ids": list(self.model_evidence_ids),
            "reasoning": self.reasoning,
            "policy": self.policy,
            "local_kb_decisive": self.local_kb_decisive,
            "model_knowledge_used": self.model_knowledge_used,
            "agreement": self.agreement,
            "document_effect": self.document_effect,
        }


@dataclass
class ClaimLedger:
    case_id: str
    extraction: dict = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)
    evidence: list[ClaimEvidence] = field(default_factory=list)
    claim_verdicts: list[ClaimVerdict] = field(default_factory=list)
    context_evidence: list[EvidenceSpan] = field(default_factory=list)
    aggregation: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    request_scoped: bool = True
    version: str = "claim-ledger/1.0"

    def to_public(self) -> dict:
        return {
            "version": self.version,
            "request_scoped": self.request_scoped,
            "extraction": self.extraction,
            "claims": [claim.to_public() for claim in self.claims],
            "evidence": [item.to_public() for item in self.evidence],
            "claim_verdicts": [item.to_public() for item in self.claim_verdicts],
            "context_evidence": [item.to_public() for item in self.context_evidence],
            "aggregation": self.aggregation,
            "warnings": self.warnings,
            "notices": self.notices,
            "stats": self.stats,
        }


def _valid_health_topics(topic_catalog, values: Any) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    valid = topic_catalog.names if topic_catalog else set()
    result = []
    for value in values:
        text = _clean(value, 40)
        if text in valid and text not in result:
            result.append(text)
    return tuple(result[:2])


def normalize_claim_payload(
    payload: dict,
    *,
    original_text: str,
    topic_catalog,
    max_claims: int = 5,
    max_queries: int = 3,
) -> list[Claim]:
    raw_claims = payload.get("claims") if isinstance(payload, dict) else None
    if not isinstance(raw_claims, list):
        return []
    claims: list[Claim] = []
    seen: set[str] = set()
    for raw in raw_claims:
        if not isinstance(raw, dict):
            continue
        text = _clean(raw.get("text", ""), 200)
        if not text:
            continue
        normalized = normalize_text(text)
        if normalized in seen:
            continue
        seen.add(normalized)
        start = original_text.find(text)
        if start < 0:
            start = original_text.find(normalized)
        end = start + len(text) if start >= 0 else None
        claim_type = str(raw.get("claim_type", "other") or "other")
        if claim_type not in CLAIM_TYPES:
            claim_type = "other"
        stance = str(raw.get("stance", "asserting") or "asserting")
        if stance not in CLAIM_STANCES:
            stance = "unclear"
        original_stripped = original_text.strip()
        if stance != "debunking" and (
            original_stripped.endswith(("？", "?"))
            or re.search(r"(会不会|是否|能不能|该不该|吗|呢)\s*[？?]?$", original_stripped)
        ):
            stance = "asking"
            if claim_type != "debunking":
                claim_type = "question"
        entities = []
        if isinstance(raw.get("entities"), list):
            for value in raw["entities"]:
                item = _clean(value, 40)
                if item and item not in entities:
                    entities.append(item)
        queries = []
        if isinstance(raw.get("queries"), list):
            for value in raw["queries"]:
                item = _clean(value, 80)
                if item and item not in queries:
                    queries.append(item)
        if not queries:
            queries = [text]
        try:
            centrality = float(raw.get("centrality", 0.5))
        except (TypeError, ValueError):
            centrality = 0.5
        try:
            confidence = float(raw.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        claims.append(
            Claim(
                id=f"cl{len(claims) + 1}",
                text=text,
                claim_type=claim_type,
                entities=tuple(entities[:8]),
                health_topics=_valid_health_topics(topic_catalog, raw.get("health_topics")),
                negated=bool(raw.get("negated", False)) or has_negated_claim(text),
                quoted=bool(raw.get("quoted", False)),
                stance=stance,
                centrality=max(0.0, min(1.0, centrality)),
                confidence=max(0.0, min(1.0, confidence)),
                queries=tuple(queries[:max_queries]),
                extraction="llm",
                verbatim=start >= 0,
                source_start=start if start >= 0 else None,
                source_end=end,
            )
        )
        if len(claims) >= max_claims:
            break
    return claims


def _detect_stance(text: str, start: int, end: int) -> str:
    normalized = normalize_text(text)
    sentence = normalized[start:end].strip()
    if (
        is_question_context(normalized, start, end)
        or sentence.endswith(("？", "?"))
        or re.search(r"(吗|呢|么)\s*[？?]?$", sentence)
    ):
        return "asking"
    if is_debunking_sentence(normalized, start):
        return "debunking"
    if any(cue in normalized for cue in _REPORTED_CUES):
        return "reported"
    return "asserting"


def _detect_health_topics(text: str, topic_catalog) -> tuple[str, ...]:
    if not topic_catalog:
        return ()
    found = []
    for item in topic_catalog.topics:
        name = item.get("topic", "")
        examples = item.get("examples", []) or []
        if name and (name in text or any(str(example) in text for example in examples)):
            found.append(name)
    return tuple(found[:2])


def heuristic_extract_claims(
    text: str,
    *,
    topic_catalog,
    max_claims: int = 5,
    max_queries: int = 3,
) -> list[Claim]:
    normalized = normalize_text(text)
    spans = split_sentences(normalized)
    if not spans:
        spans = [(0, len(normalized))]
    scored: list[tuple[float, int, int, str]] = []
    for index, (start, end) in enumerate(spans):
        sentence = normalized[start:end].strip()
        if len(sentence) < 4:
            continue
        if not is_health_related(sentence):
            continue
        score = 2.0
        score += min(4, sum(1 for cue in _STRONG_CUES if cue in sentence))
        if has_promo(sentence):
            score += 1.0
        if is_debunking_sentence(normalized, start):
            score += 0.6
        if index == 0:
            score += 0.4
        if score <= 0:
            continue
        scored.append((score, start, end, sentence))
    if not scored:
        return []
    scored.sort(key=lambda item: (-item[0], item[1]))
    selected = sorted(scored[:max_claims], key=lambda item: item[1])
    max_score = max(item[0] for item in selected) or 1.0
    claims: list[Claim] = []
    for index, (score, start, end, sentence) in enumerate(selected, 1):
        stance = _detect_stance(normalized, start, end)
        topics = _detect_health_topics(sentence, topic_catalog)
        queries = [sentence]
        if topics:
            queries.extend(topics)
        claim = Claim(
            id=f"cl{index}",
            text=_clean(sentence, 200),
            claim_type="question" if stance == "asking" else "other",
            entities=topics,
            health_topics=topics,
            negated=has_negated_claim(sentence),
            quoted=any(cue in sentence for cue in _REPORTED_CUES),
            stance=stance,
            centrality=max(0.1, min(1.0, score / max_score)),
            confidence=0.55,
            queries=tuple(_clean(item, 80) for item in queries[:max_queries]),
            extraction="heuristic",
            verbatim=True,
            source_start=start,
            source_end=end,
        )
        claims.append(claim)
    return claims


def load_topic_catalog():
    from .kb_schema import load_health_topics

    return load_health_topics()
