# -*- coding: utf-8 -*-
"""Evidence provider abstraction: local KB now, external search later."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .claims import Claim, EvidenceSpan, sanitize_snippet
from .retrieval import KnowledgeBase
from .text import short_hash


@dataclass(frozen=True)
class ProviderContext:
    taxonomy: object
    meta: dict
    top_k: int
    max_evidence: int
    max_queries: int
    semantic_min_score: float
    llm_enabled: bool
    model_knowledge_enabled: bool
    rules_context: dict


class EvidenceProvider(Protocol):
    name: str
    source_kind: str

    def available(self, context: ProviderContext) -> bool: ...

    def retrieve(self, claim: Claim, context: ProviderContext) -> list[EvidenceSpan]: ...


class LocalKBProvider:
    name = "local_kb"
    source_kind = "local_kb"

    def __init__(self, kb: KnowledgeBase):
        self.kb = kb

    def available(self, context: ProviderContext) -> bool:
        return True

    def retrieve(self, claim: Claim, context: ProviderContext) -> list[EvidenceSpan]:
        queries: list[str] = []
        for query in (claim.text, *claim.queries):
            query = str(query or "").strip()[:80]
            if query and query not in queries:
                queries.append(query)
        queries = queries[: max(1, context.max_queries)]
        by_fact: dict[str, EvidenceSpan] = {}
        for query in queries:
            for hit in self.kb.search(query, top_k=max(1, context.top_k)):
                fact = hit.fact
                # A negated claim ("不能自行停用…") must not be treated as a
                # direct conflict merely because a misinfo pattern matches the
                # embedded positive phrase. Let support patterns/LLM handle it.
                if hit.matched_spans and not claim.negated:
                    stance, strength, priority = "refutes", "direct", 100
                elif hit.support_spans and hit.score >= 0.2:
                    stance, strength, priority = "supports", "direct", 100
                else:
                    stance, strength, priority = "neutral", "weak", 40
                span = EvidenceSpan(
                    id="ev_" + short_hash(f"{claim.id}:{fact.id}:{stance}", 10),
                    claim_id=claim.id,
                    source_kind="local_kb",
                    provider=self.name,
                    stance=stance,
                    strength=strength,
                    authority="authoritative",
                    priority=priority,
                    title=fact.title,
                    snippet=f"{fact.fact} {fact.explanation}"[:400],
                    fact_id=fact.id,
                    matched_spans=tuple(hit.matched_spans[:5]),
                    support_spans=tuple(hit.support_spans[:5]),
                    query=query,
                    score=hit.score,
                    confidence=min(0.95, 0.6 + hit.score / 2),
                    citation=bool(fact.sources),
                    sources=tuple(fact.sources) if fact.sources else (),
                    reasoning=(
                        f"与知识卡《{fact.title}》冲突"
                        if stance == "refutes"
                        else f"与知识卡《{fact.title}》一致"
                        if stance == "supports"
                        else f"知识卡《{fact.title}》主题相关"
                    ),
                )
                existing = by_fact.get(fact.id)
                if existing is None:
                    by_fact[fact.id] = span
                    continue
                if (span.priority, span.score) > (existing.priority, existing.score):
                    by_fact[fact.id] = span
                else:
                    merged_spans = tuple(
                        dict.fromkeys(existing.matched_spans + span.matched_spans)
                    )
                    existing.matched_spans = merged_spans[:5]
                    existing.support_spans = tuple(
                        dict.fromkeys(existing.support_spans + span.support_spans)
                    )[:5]
        spans = sorted(by_fact.values(), key=lambda item: (-item.priority, -item.score, item.fact_id or ""))
        for rank, span in enumerate(spans, 1):
            span.rank = rank
        return spans[: max(1, context.max_evidence)]


class ModelKnowledgeProvider:
    name = "model_knowledge"
    source_kind = "model_knowledge"

    def available(self, context: ProviderContext) -> bool:
        return bool(context.llm_enabled and context.model_knowledge_enabled)

    def retrieve(self, claim: Claim, context: ProviderContext) -> list[EvidenceSpan]:
        # Model knowledge is produced inside the verification call, not as a
        # separate per-claim retrieval call.
        return []

    @staticmethod
    def from_notes(claim: Claim, notes: list[dict]) -> list[EvidenceSpan]:
        spans: list[EvidenceSpan] = []
        for note in notes or []:
            if not isinstance(note, dict):
                continue
            snippet = sanitize_snippet(str(note.get("note", "") or ""), 300)
            if not snippet:
                continue
            stance = str(note.get("stance", "neutral") or "neutral")
            if stance not in {"supports", "refutes", "neutral", "insufficient"}:
                stance = "neutral"
            try:
                confidence = float(note.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            spans.append(
                EvidenceSpan(
                    id="evm_" + short_hash(f"{claim.id}:{len(spans)}:{snippet}", 10),
                    claim_id=claim.id,
                    source_kind="model_knowledge",
                    provider="model_knowledge",
                    stance=stance,
                    strength="secondary",
                    authority="secondary",
                    priority=20,
                    title="模型内部知识（未经核验）",
                    snippet=snippet,
                    confidence=max(0.0, min(0.65, confidence)),
                    citation=False,
                    sources=(),
                    reasoning=snippet,
                )
            )
        return spans


class SearchEvidenceProvider:
    """Future external search/fact-check adapter (not enabled in phase 1)."""

    name = "search"
    source_kind = "web_search"

    def available(self, context: ProviderContext) -> bool:
        return False

    def retrieve(self, claim: Claim, context: ProviderContext) -> list[EvidenceSpan]:
        raise NotImplementedError("外部搜索 Provider 尚未实现；当前只启用 local_kb 与 model_knowledge")


def build_providers(
    names: tuple[str, ...],
    kb: KnowledgeBase,
    *,
    model_knowledge_enabled: bool,
) -> tuple[list[EvidenceProvider], list[str]]:
    warnings: list[str] = []
    selected = list(names or ())
    if "local_kb" not in selected:
        selected.insert(0, "local_kb")
        warnings.append("证据提供者未包含 local_kb，已强制启用")
    providers: list[EvidenceProvider] = []
    for name in selected:
        if name == "local_kb":
            providers.append(LocalKBProvider(kb))
        elif name == "model_knowledge":
            if model_knowledge_enabled:
                providers.append(ModelKnowledgeProvider())
            else:
                warnings.append("model_knowledge 已禁用")
        elif name == "search":
            warnings.append("search provider 尚未实现，已忽略")
        else:
            warnings.append(f"未知证据提供者：{name}")
    return providers, warnings
