# -*- coding: utf-8 -*-
"""Orchestration for the request-scoped claim-evidence pipeline."""
from __future__ import annotations

from dataclasses import dataclass

from .claim_llm import CallBudget, ClaimExtractor, ClaimLLMError, ClaimVerifier
from .claim_policy import aggregate_document_verdict, apply_claim_policy
from .claims import ClaimEvidence, ClaimLedger, EvidenceSpan
from .config import ClaimSettings, LLMSettings
from .evidence import ModelKnowledgeProvider, ProviderContext, build_providers
from .llm_client import LLMClient
from .retrieval import KnowledgeBase
from .taxonomy import Taxonomy


@dataclass
class ClaimPipelineResult:
    verdict: dict
    dimensions: dict[str, list[str]]
    ledger: ClaimLedger
    llm_info: dict
    fallback_reason: str = ""


_STRONG_LABELS = {
    "夸大功效",
    "误导就医用药",
    "伪科学概念",
    "绝对化断言",
    "诱导停药换药",
    "诱导购买商品",
    "私域引流",
    "商品带货",
    "私域转化",
    "患者见证现身说法",
    "情绪化标题党",
}


class ClaimPipeline:
    def __init__(
        self,
        kb: KnowledgeBase,
        taxonomy: Taxonomy,
        llm_settings: LLMSettings,
        claim_settings: ClaimSettings,
    ):
        self.kb = kb
        self.taxonomy = taxonomy
        self.llm_settings = llm_settings
        self.settings = claim_settings
        self.client = LLMClient(llm_settings)
        self.extractor = ClaimExtractor(self.client, claim_settings, taxonomy)
        self.verifier = ClaimVerifier(self.client, claim_settings, taxonomy)
        self.providers, self.provider_warnings = build_providers(
            claim_settings.providers,
            kb,
            model_knowledge_enabled=llm_settings.enabled,
        )

    def _rule_context(self, text: str, dims: dict, health_related: bool) -> dict:
        labels: set[str] = set()
        for dim in dims.values():
            labels.update(dim.label_names)
        promotion = bool(labels & {"诱导购买商品", "私域引流", "商品带货", "私域转化"})
        return {
            "health_related": health_related,
            "strong_rule_signal": bool(labels & _STRONG_LABELS),
            "promotion": promotion,
            "model_refuted_count": 0,
        }

    def _pick_fact_id(
        self,
        verdict: dict,
        claim_verdicts: list,
        evidence_map: dict[str, list[EvidenceSpan]],
    ) -> str | None:
        label = verdict.get("label")
        if label not in {"谣言", "误导", "可信"}:
            return None
        spans: list[EvidenceSpan] = []
        for item in claim_verdicts:
            spans.extend(
                span
                for span in evidence_map.get(item.claim_id, [])
                if span.id in set(item.local_evidence_ids)
            )
        if not spans:
            return verdict.get("evidence_fact")
        if label == "可信":
            candidates = [span for span in spans if span.stance == "supports"]
        elif label == "谣言":
            candidates = [span for span in spans if span.stance == "refutes"]
        else:
            candidates = [span for span in spans if span.stance in {"refutes", "supports"}]
        candidates = [span for span in candidates if span.fact_id]
        if not candidates:
            return verdict.get("evidence_fact")
        best = max(candidates, key=lambda span: (span.priority, span.score))
        return best.fact_id

    def run(
        self,
        text: str,
        meta: dict,
        dims: dict,
        hits: list,
        legacy_verdict: dict,
        *,
        case_id: str,
        health_related: bool,
        require_llm: bool,
        use_llm: bool = True,
    ) -> ClaimPipelineResult:
        budget = CallBudget(max_calls=self.settings.max_llm_calls)
        warnings = list(self.provider_warnings)
        ledger = ClaimLedger(case_id=case_id)
        if not use_llm or not self.client.enabled:
            claims, extraction_info = self.extractor.extract(
                text, meta, budget, use_llm=False
            )
            pipeline_status = "degraded"
        else:
            claims, extraction_info = self.extractor.extract(
                text, meta, budget, use_llm=True
            )
            pipeline_status = "ok"
        ledger.extraction = extraction_info
        ledger.claims = claims
        if not claims:
            ledger.warnings = warnings + ["未抽取到可用主张"]
            return ClaimPipelineResult(
                verdict=legacy_verdict,
                dimensions={},
                ledger=ledger,
                llm_info={
                    "used": False,
                    "status": "no_claims",
                    "calls": budget.calls,
                    "usage": budget.usage,
                    "extraction": extraction_info,
                },
                fallback_reason="no_claims",
            )

        rule_context = self._rule_context(text, dims, health_related)
        context = ProviderContext(
            taxonomy=self.taxonomy,
            meta=meta,
            top_k=self.settings.top_k,
            max_evidence=self.settings.evidence_max,
            max_queries=self.settings.max_queries,
            semantic_min_score=self.settings.kb_semantic_min_score,
            llm_enabled=self.client.enabled,
            model_knowledge_enabled=self.client.enabled,
            rules_context=rule_context,
        )
        evidence_map: dict[str, list[EvidenceSpan]] = {}
        for claim in claims:
            spans: list[EvidenceSpan] = []
            for provider in self.providers:
                if provider.name == "model_knowledge":
                    continue
                if provider.available(context):
                    spans.extend(provider.retrieve(claim, context))
            evidence_map[claim.id] = spans
            ledger.evidence.append(
                ClaimEvidence(claim_id=claim.id, queries=claim.queries, spans=spans)
            )

        llm_verdicts: dict[str, dict] = {}
        llm_dims: dict[str, list[str]] = {}
        verification_info = {"status": "disabled", "source": "none"}
        llm_error = ""
        if use_llm and self.client.enabled:
            try:
                llm_verdicts, llm_dims, verification_info = self.verifier.verify(
                    text, meta, claims, evidence_map, rule_context, budget
                )
            except ClaimLLMError as exc:
                llm_error = str(exc)
                if require_llm:
                    raise
                warnings.append(f"主张核验失败，使用本地证据降级：{exc}")
                verification_info = {
                    "status": "fallback",
                    "source": "none",
                    "message": str(exc)[:300],
                }

        model_spans: dict[str, list[EvidenceSpan]] = {}
        for claim in claims:
            local_decisive = any(
                span.source_kind == "local_kb"
                and span.strength in {"direct", "semantic"}
                for span in evidence_map.get(claim.id, [])
            )
            if local_decisive:
                continue
            notes = (llm_verdicts.get(claim.id) or {}).get("model_knowledge", [])
            spans = ModelKnowledgeProvider.from_notes(claim, notes)
            if spans:
                model_spans[claim.id] = spans
                evidence_map[claim.id].extend(spans)
                evidence_item = next(
                    item for item in ledger.evidence if item.claim_id == claim.id
                )
                evidence_item.spans.extend(spans)

        rule_context["model_refuted_count"] = sum(
            1
            for claim in claims
            if claim.centrality >= 0.5
            and any(span.stance == "refutes" for span in model_spans.get(claim.id, []))
        )

        claim_verdicts = []
        for claim in claims:
            verdict = apply_claim_policy(
                claim,
                llm_verdicts.get(claim.id),
                evidence_map.get(claim.id, []),
                rule_context,
                self.settings,
            )
            claim_verdicts.append(verdict)
        ledger.claim_verdicts = claim_verdicts
        ledger.context_evidence = []
        ledger.warnings = warnings

        document = aggregate_document_verdict(
            claims=claims,
            claim_verdicts=claim_verdicts,
            legacy_verdict=legacy_verdict,
            health_related=health_related,
            settings=self.settings,
        )
        fact_id = self._pick_fact_id(document, claim_verdicts, evidence_map)
        if fact_id:
            local_ids = {hit.fact.id for hit in hits}
            if fact_id in local_ids:
                document["evidence_fact"] = fact_id
            else:
                document["evidence_fact"] = None
        model_used = any(claim.model_knowledge_used for claim in claim_verdicts)
        if model_used:
            ledger.notices.append(
                "本次研判的部分主张使用了模型内部知识，未经外部检索核实，不构成权威引用。"
            )
        if document.get("evidence_strength") == "secondary":
            document.setdefault("summary", "")
            if "模型内部知识" not in document["summary"]:
                document["summary"] += " 该结论使用了模型内部知识，建议权威机构复核。"
        ledger.aggregation = {
            "policy_version": "claim-policy/1.0",
            "label": document.get("label"),
            "source": document.get("source"),
            "evidence_strength": document.get("evidence_strength"),
            "dominant_claim_id": document.get("claim_id"),
            "model_knowledge_used": model_used,
            "llm_dimensions": llm_dims,
        }
        ledger.stats = {
            "claims": len(claims),
            "local_evidence": sum(
                1 for item in ledger.evidence for span in item.spans if span.source_kind == "local_kb"
            ),
            "model_evidence": sum(len(items) for items in model_spans.values()),
            "unresolved": sum(1 for item in claim_verdicts if item.policy == "unresolved_or_below_gate"),
            "llm_calls": budget.calls,
            "usage": budget.usage,
        }
        llm_info = {
            "used": bool(use_llm and self.client.enabled),
            "status": pipeline_status if not llm_error else "fallback",
            "calls": budget.calls,
            "usage": budget.usage,
            "extraction": extraction_info,
            "verification": verification_info,
            "model": self.llm_settings.model,
        }
        if llm_error:
            llm_info["message"] = llm_error[:300]
        fallback_reason = ""
        if extraction_info.get("status") == "fallback":
            fallback_reason = "claim_extraction_fallback"
        elif llm_error:
            fallback_reason = "llm_failed"
        return ClaimPipelineResult(
            verdict=document,
            dimensions=llm_dims,
            ledger=ledger,
            llm_info=llm_info,
            fallback_reason=fallback_reason,
        )
