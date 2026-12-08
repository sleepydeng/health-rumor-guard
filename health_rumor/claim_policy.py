# -*- coding: utf-8 -*-
"""Deterministic evidence-priority policy for claim-mode verdicts."""
from __future__ import annotations

from .claims import Claim, ClaimVerdict, EvidenceSpan
from .config import ClaimSettings

HIGH_IMPACT_CODES = {"C4", "C6", "C8", "C10"}
VERDICTS = {"谣言", "误导", "存疑", "可信", "非健康"}
_ABSOLUTE_CUES = (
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
    "包治",
    "烧坏",
    "变傻",
    "失明",
    "烂脚",
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _local_spans(evidence: list[EvidenceSpan], stance: str, strengths: set[str]) -> list[EvidenceSpan]:
    return [
        span
        for span in evidence
        if span.source_kind == "local_kb"
        and span.stance == stance
        and span.strength in strengths
    ]


def _model_spans(evidence: list[EvidenceSpan]) -> list[EvidenceSpan]:
    return [span for span in evidence if span.source_kind == "model_knowledge"]


def _cited_spans(evidence: list[EvidenceSpan], ids: tuple[str, ...] | list[str]) -> list[EvidenceSpan]:
    wanted = set(ids or ())
    return [span for span in evidence if span.id in wanted]


def _absolute_cue(text: str) -> bool:
    return any(cue in text for cue in _ABSOLUTE_CUES)


def _stance_effect(label: str, stance: str, centrality: float, promotion: bool) -> str:
    if stance == "asking":
        return "存疑"
    if label == "谣言":
        if stance == "debunking":
            return "可信"
        if stance == "reported":
            return "误导" if promotion and centrality >= 0.5 else "存疑"
        return "谣言"
    if label == "可信":
        if stance == "reported":
            return "存疑"
        return "可信"
    return label if label in VERDICTS else "存疑"


def apply_claim_policy(
    claim: Claim,
    llm_claim: dict | None,
    evidence: list[EvidenceSpan],
    rule_context: dict,
    settings: ClaimSettings,
) -> ClaimVerdict:
    promotion = bool(rule_context.get("promotion", False))
    strong_rule = bool(rule_context.get("strong_rule_signal", False))
    llm_label = str((llm_claim or {}).get("verdict", "") or "")
    if llm_label not in VERDICTS:
        llm_label = ""
    try:
        llm_conf = float((llm_claim or {}).get("confidence", 0.0))
    except (TypeError, ValueError):
        llm_conf = 0.0
    llm_conf = _clamp(llm_conf, 0.0, 1.0)
    cited = _cited_spans(evidence, (llm_claim or {}).get("evidence_ids", []))

    # Upgrade a cited weak local hit to semantic evidence only when the model
    # cites it and is reasonably confident. The card remains authoritative.
    for span in cited:
        if (
            span.source_kind == "local_kb"
            and span.strength == "weak"
            and span.score >= settings.kb_semantic_min_score
            and llm_conf >= 0.6
            and llm_label in {"谣言", "误导", "可信"}
        ):
            span.strength = "semantic"
            span.priority = 90
            span.semantic = True

    conflict = _local_spans(evidence, "refutes", {"direct", "semantic"})
    support = _local_spans(evidence, "supports", {"direct", "semantic"})
    model = _model_spans(evidence)
    local_ids = tuple(span.id for span in (conflict or support))
    model_ids = tuple(span.id for span in model)

    if claim.stance == "asking":
        return ClaimVerdict(
            claim_id=claim.id,
            label="存疑",
            confidence=0.5,
            primary_source="rules",
            evidence_ids=tuple(span.id for span in evidence if span.source_kind == "local_kb")[:3],
            local_evidence_ids=local_ids,
            model_evidence_ids=(),
            reasoning="内容为提问，不能直接作为断言传播；建议核实后再判断。",
            policy="question_guard",
            local_kb_decisive=False,
            model_knowledge_used=False,
            agreement="rules_only",
            document_effect="存疑",
        )

    if conflict:
        label = "谣言"
        effect = _stance_effect(label, claim.stance, claim.centrality, promotion)
        confidence = _clamp(0.74 + 0.18 * max(span.score for span in conflict), 0.74, 0.97)
        agreement = "local_llm_agree" if llm_label == label else "local_overrode_llm"
        return ClaimVerdict(
            claim_id=claim.id,
            label=label,
            confidence=confidence,
            primary_source="local_kb",
            evidence_ids=tuple(span.id for span in conflict)[:5],
            local_evidence_ids=tuple(span.id for span in conflict)[:5],
            model_evidence_ids=model_ids,
            reasoning=f"与本地知识卡《{conflict[0].title}》冲突。",
            policy="local_direct_conflict" if any(span.strength == "direct" for span in conflict) else "local_semantic_conflict",
            local_kb_decisive=True,
            model_knowledge_used=bool(model),
            agreement=agreement,
            document_effect=effect,
        )

    if support:
        label = "可信"
        effect = _stance_effect(label, claim.stance, claim.centrality, promotion)
        confidence = _clamp(0.70 + 0.22 * max(span.score for span in support), 0.70, 0.95)
        agreement = "local_llm_agree" if llm_label == label else "local_overrode_llm"
        return ClaimVerdict(
            claim_id=claim.id,
            label=label,
            confidence=confidence,
            primary_source="local_kb",
            evidence_ids=tuple(span.id for span in support)[:5],
            local_evidence_ids=tuple(span.id for span in support)[:5],
            model_evidence_ids=model_ids,
            reasoning=f"与本地知识卡《{support[0].title}》一致。",
            policy="local_direct_support" if any(span.strength == "direct" for span in support) else "local_semantic_support",
            local_kb_decisive=True,
            model_knowledge_used=bool(model),
            agreement=agreement,
            document_effect=effect,
        )

    if not llm_claim:
        health = bool(claim.health_topics) or _absolute_cue(claim.text)
        label = "存疑" if health else "非健康"
        return ClaimVerdict(
            claim_id=claim.id,
            label=label,
            confidence=0.48,
            primary_source="rules" if health else "unresolved",
            evidence_ids=tuple(span.id for span in evidence if span.source_kind == "local_kb")[:3],
            local_evidence_ids=(),
            model_evidence_ids=(),
            reasoning="本地无决定性证据，模型未返回可用核验结果。",
            policy="no_decisive_local_no_llm",
            local_kb_decisive=False,
            model_knowledge_used=False,
            agreement="unresolved" if health else "rules_only",
            document_effect=label,
        )

    if llm_label == "非健康" and not claim.health_topics and not _absolute_cue(claim.text):
        return ClaimVerdict(
            claim_id=claim.id,
            label="非健康",
            confidence=0.8,
            primary_source="model_knowledge",
            evidence_ids=(),
            local_evidence_ids=(),
            model_evidence_ids=model_ids,
            reasoning=str((llm_claim or {}).get("reasoning", ""))[:300],
            policy="model_only_non_health",
            local_kb_decisive=False,
            model_knowledge_used=True,
            agreement="llm_only",
            document_effect="非健康",
        )

    if llm_label == "谣言" and model:
        allowed = (
            llm_conf >= settings.model_only_rumor_conf
            and claim.stance == "asserting"
            and not claim.quoted
            and claim.centrality >= 0.5
            and claim.claim_type in {"efficacy", "safety_harm", "causal", "recommendation"}
            and (strong_rule or _absolute_cue(claim.text) or rule_context.get("model_refuted_count", 0) >= 2)
        )
        if allowed:
            return ClaimVerdict(
                claim_id=claim.id,
                label="谣言",
                confidence=min(0.78, llm_conf),
                primary_source="model_knowledge",
                evidence_ids=model_ids,
                local_evidence_ids=(),
                model_evidence_ids=model_ids,
                reasoning=str((llm_claim or {}).get("reasoning", ""))[:300],
                policy="model_only_rumor_gate",
                local_kb_decisive=False,
                model_knowledge_used=True,
                agreement="llm_only",
                document_effect="谣言",
            )

    if llm_label == "误导" and model:
        allowed = (
            llm_conf >= 0.7
            and claim.stance == "asserting"
            and claim.centrality >= 0.4
            and (strong_rule or promotion or claim.claim_type == "promotion")
        )
        if allowed:
            return ClaimVerdict(
                claim_id=claim.id,
                label="误导",
                confidence=min(0.70, llm_conf),
                primary_source="model_knowledge",
                evidence_ids=model_ids,
                local_evidence_ids=(),
                model_evidence_ids=model_ids,
                reasoning=str((llm_claim or {}).get("reasoning", ""))[:300],
                policy="model_only_misleading_gate",
                local_kb_decisive=False,
                model_knowledge_used=True,
                agreement="llm_only",
                document_effect="误导",
            )

    if llm_label == "可信" and model:
        return ClaimVerdict(
            claim_id=claim.id,
            label="可信",
            confidence=min(0.65, llm_conf),
            primary_source="model_knowledge",
            evidence_ids=model_ids,
            local_evidence_ids=(),
            model_evidence_ids=model_ids,
            reasoning="模型内部知识倾向可信，但缺少本地权威证据，文档结论强制降为存疑。",
            policy="model_only_credible_capped",
            local_kb_decisive=False,
            model_knowledge_used=True,
            agreement="llm_only",
            document_effect="存疑",
        )

    return ClaimVerdict(
        claim_id=claim.id,
        label="存疑",
        confidence=0.5,
        primary_source="rules" if strong_rule else "unresolved",
        evidence_ids=tuple(span.id for span in evidence if span.source_kind == "local_kb")[:3],
        local_evidence_ids=(),
        model_evidence_ids=model_ids,
        reasoning="本地无决定性证据，模型结论未达到可采纳门槛。",
        policy="unresolved_or_below_gate",
        local_kb_decisive=False,
        model_knowledge_used=bool(model),
        agreement="llm_only" if model else "unresolved",
        document_effect="存疑",
    )


def aggregate_document_verdict(
    *,
    claims: list[Claim],
    claim_verdicts: list[ClaimVerdict],
    legacy_verdict: dict,
    health_related: bool,
    settings: ClaimSettings,
) -> dict:
    if not claims:
        if not health_related:
            return {
                "label": "非健康",
                "confidence": 0.86,
                "source": "claims+rules",
                "summary": "内容未涉及健康、医疗、养生或保健主题。",
                "evidence_fact": None,
                "evidence_strength": "none",
                "claim_id": None,
                "evidence_ids": [],
            }
        return {
            "label": "存疑",
            "confidence": 0.5,
            "source": "claims+rules",
            "summary": "未能从内容中抽取可用主张，保留规则研判结果。",
            "evidence_fact": legacy_verdict.get("evidence_fact"),
            "evidence_strength": "rules",
            "claim_id": None,
            "evidence_ids": [],
        }
    health = health_related or any(claim.health_topics for claim in claims) or any(
        verdict.document_effect != "非健康" for verdict in claim_verdicts
    )
    if not health:
        return {
            "label": "非健康",
            "confidence": 0.86,
            "source": "claims+rules",
            "summary": "内容未涉及健康、医疗、养生或保健主题。",
            "evidence_fact": None,
            "evidence_strength": "none",
            "claim_id": None,
            "evidence_ids": [],
        }

    local_rumor = [v for v in claim_verdicts if v.local_kb_decisive and v.document_effect == "谣言"]
    local_support = [v for v in claim_verdicts if v.local_kb_decisive and v.document_effect == "可信"]
    weighted = [
        (claim.centrality, verdict)
        for claim, verdict in zip(claims, claim_verdicts)
        if verdict.document_effect != "非健康"
    ]
    total = sum(weight for weight, _ in weighted) or 1.0
    rumor_weight = sum(weight for weight, v in weighted if v.document_effect == "谣言")
    support_weight = sum(weight for weight, v in weighted if v.document_effect == "可信")
    mislead_weight = sum(weight for weight, v in weighted if v.document_effect == "误导")

    label = "存疑"
    source = "claims+rules"
    evidence_strength = "rules"
    dominant = max(weighted, key=lambda item: item[0])[1] if weighted else None

    mixed_weight = sum(
        weight
        for weight, verdict in weighted
        if verdict.document_effect == "可信" and verdict.local_kb_decisive
    )
    if local_rumor:
        if mixed_weight >= 0.25 * total:
            label = "误导"
            source = "claims+mixed"
        else:
            label = "谣言"
            source = "claims+local_kb"
        evidence_strength = "authoritative"
        dominant = max(local_rumor, key=lambda v: v.confidence)
    elif local_support:
        if mislead_weight >= 0.3 * total:
            label = "误导"
        else:
            label = "可信"
        source = "claims+local_kb"
        evidence_strength = "authoritative"
        dominant = max(local_support, key=lambda v: v.confidence)
    elif (
        legacy_verdict.get("label") == "谣言"
        and legacy_verdict.get("source") == "rag"
        and not (
            any(claim.negated for claim in claims)
            and not any(v.local_kb_decisive for v in claim_verdicts)
        )
    ):
        label = "谣言"
        source = "claims+local_kb"
        evidence_strength = "authoritative"
    elif legacy_verdict.get("label") == "可信" and legacy_verdict.get("source") == "rag":
        label = "误导" if any(v.document_effect == "谣言" for v in claim_verdicts) else "可信"
        source = "claims+local_kb"
        evidence_strength = "authoritative"
    elif rumor_weight >= 0.5 * total and dominant is not None and dominant.document_effect == "谣言":
        label = "谣言"
        source = "claims+model_knowledge" if dominant.model_knowledge_used else "claims+mixed"
        evidence_strength = "secondary" if dominant.model_knowledge_used else "rules"
    elif rumor_weight > 0 and support_weight > 0:
        label = "误导"
        source = "claims+mixed"
        evidence_strength = "rules"
    elif mislead_weight >= 0.3 * total:
        label = "误导"
        source = "claims+mixed"
        evidence_strength = "rules"
    elif legacy_verdict.get("label") == "误导" and legacy_verdict.get("source") == "rules":
        label = "误导"
        source = "claims+rules"
        evidence_strength = "rules"

    evidence_ids = [span_id for span_id in (dominant.evidence_ids if dominant else ()) if span_id]
    fact_id = legacy_verdict.get("evidence_fact")
    if dominant and dominant.local_evidence_ids:
        local_span_ids = set(dominant.local_evidence_ids)
        fact_id = legacy_verdict.get("evidence_fact") if label in {"谣言", "可信"} else fact_id
    if label == "存疑":
        fact_id = None
    if label == "非健康":
        fact_id = None

    conf_map = {
        "authoritative": 0.9,
        "secondary": 0.7,
        "rules": 0.6,
        "none": 0.5,
    }
    confidence = conf_map.get(evidence_strength, 0.5)
    if dominant:
        confidence = max(confidence, dominant.confidence)

    summary = {
        "谣言": "内容中的核心主张与可信证据冲突，整体判为谣言。",
        "误导": "内容包含夸大、片面或混合真假的主张，整体判为误导。",
        "可信": "内容中的核心主张与本地权威证据一致。",
        "存疑": "本地证据不足，模型结论未达到可采纳门槛，建议权威机构复核。",
        "非健康": "内容未涉及健康、医疗、养生或保健主题。",
    }[label]
    if source == "claims+model_knowledge":
        summary += " 该结论使用了模型内部知识，未经外部检索核实。"

    return {
        "label": label,
        "confidence": round(min(0.97, max(0.4, confidence)), 3),
        "source": source,
        "summary": summary,
        "evidence_fact": fact_id,
        "evidence_strength": evidence_strength,
        "claim_id": dominant.claim_id if dominant else None,
        "evidence_ids": evidence_ids[:5],
    }


def filter_claim_dimensions(
    llm_dims: dict[str, list[str]],
    *,
    verdict_label: str,
    local_corroborated: set[str],
    taxonomy,
) -> dict[str, list[str]]:
    """Keep only labels that may safely enter the deterministic risk engine."""
    filtered: dict[str, list[str]] = {}
    for code, labels in (llm_dims or {}).items():
        if code in {"C1", "C12"}:
            continue
        valid = taxonomy.valid_labels(code)
        kept = []
        for label in labels or []:
            if label not in valid:
                continue
            if code in HIGH_IMPACT_CODES:
                if verdict_label not in {"谣言", "误导"}:
                    continue
                if label not in local_corroborated:
                    continue
            if label not in kept:
                kept.append(label)
        if kept:
            filtered[code] = kept
    return filtered
