# -*- coding: utf-8 -*-
"""研判主流水线：规则分类 → RAG 核验 → 必需的大模型复核 → 风险分级 → 归口与科普卡。"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache

from .classifier import DimensionResult, LabelHit, RuleClassifier
from .config import DISCLAIMER, MAX_INPUT_CHARS, TOP_K_EVIDENCE, LLMSettings, degraded_allowed
from .explain import build_narrative, build_science_card
from .llm import LLMAdvisor, LLMUnavailableError, merge_dimensions
from .retrieval import EvidenceHit, KnowledgeBase
from .risk import route_agencies, score_risk
from .taxonomy import Taxonomy, load_taxonomy
from .text import is_health_related, normalize_text

def _clamp_int(value, default: int, low: int, high: int) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


class Analyzer:
    def __init__(
        self,
        taxonomy: Taxonomy | None = None,
        kb: KnowledgeBase | None = None,
        llm: LLMAdvisor | None = None,
        require_llm: bool | None = None,
    ):
        self.taxonomy = taxonomy or load_taxonomy()
        self.kb = kb or KnowledgeBase()
        self.classifier = RuleClassifier(self.taxonomy)
        self.llm = llm if llm is not None else LLMAdvisor(LLMSettings.from_env())
        if require_llm is None:
            require_llm = not degraded_allowed()
        self.require_llm = require_llm
        if self.require_llm and not self.llm.enabled:
            raise LLMUnavailableError(
                "大模型为必需组件，但尚未配置。请设置 HRG_LLM_BASE_URL、HRG_LLM_MODEL"
                "（以及需要时的 HRG_LLM_API_KEY），或复制 .env.example 为 .env。"
            )

    # ------------------------------------------------------------------ meta
    def _normalize_meta(self, meta: dict | None) -> dict:
        meta = dict(meta or {})
        platform = str(meta.get("platform", "其他") or "其他").strip()
        if platform not in self.taxonomy.meta.get("platforms", {}):
            platform = "其他"
        techniques = meta.get("techniques", []) or []
        if not isinstance(techniques, list):
            techniques = []
        techniques = [str(x) for x in techniques if str(x) in self.taxonomy.meta.get("techniques", {})]
        audiences = meta.get("declared_audience", []) or []
        if not isinstance(audiences, list):
            audiences = []
        valid_aud = self.taxonomy.valid_labels("C9")
        audiences = [str(x) for x in audiences if str(x) in valid_aud]
        return {
            "platform": platform,
            "account_count": _clamp_int(meta.get("account_count", 1), 1, 1, 100000),
            "views": _clamp_int(meta.get("views", 0), 0, 0, 2_000_000_000),
            "techniques": techniques,
            "declared_audience": audiences,
        }

    # --------------------------------------------------------------- verdict
    def _decide_verdict(
        self, text: str, dims: dict[str, DimensionResult], hits: list[EvidenceHit]
    ) -> dict:
        health = is_health_related(text) or any(h.matched_spans or h.support_spans for h in hits)
        mis = next((h for h in hits if h.matched_spans), None)
        sup = next((h for h in hits if h.support_spans), None)

        if mis is not None:
            confidence = min(0.97, 0.74 + 0.18 * mis.score + 0.03 * min(2, len(mis.matched_spans) - 1))
            return {
                "label": "谣言",
                "confidence": round(confidence, 3),
                "source": "rag",
                "summary": f"与可信知识库《{mis.fact.title}》冲突：{mis.fact.fact}",
                "evidence_fact": mis.fact.id,
            }

        if sup is not None and sup.score >= 0.2:
            confidence = min(0.95, 0.70 + 0.22 * sup.score)
            return {
                "label": "可信",
                "confidence": round(confidence, 3),
                "source": "rag",
                "summary": f"与可信知识库《{sup.fact.title}》一致：{sup.fact.fact}",
                "evidence_fact": sup.fact.id,
            }

        if not health:
            return {
                "label": "非健康",
                "confidence": 0.86,
                "source": "rules",
                "summary": "内容未涉及健康、医疗、养生或保健主题，不进入健康谣言研判。",
                "evidence_fact": None,
            }

        c2 = set(dims["C2"].label_names)
        c3 = set(dims["C3"].label_names)
        c5 = set(dims["C5"].label_names)
        c8 = set(dims["C8"].label_names)
        strong_claim = bool(c2 & {"夸大功效", "误导就医用药", "伪科学概念"})
        monetized = bool(c3 or (c5 - {"无明确牟利"}) or c8)
        if strong_claim and monetized:
            return {
                "label": "误导",
                "confidence": 0.68,
                "source": "rules",
                "summary": "内容存在夸大、绝对化或伪科学表述，并伴随商业转化或权威包装，可能误导健康决策。",
                "evidence_fact": None,
            }
        if strong_claim:
            return {
                "label": "存疑",
                "confidence": 0.56,
                "source": "rules",
                "summary": "内容包含可疑的健康断言，但未检索到直接对应的知识卡，建议权威机构复核。",
                "evidence_fact": None,
            }
        return {
            "label": "存疑",
            "confidence": 0.48,
            "source": "rules",
            "summary": "内容涉及健康主题，但现有证据不足以判定真伪。",
            "evidence_fact": None,
        }

    # ------------------------------------------------------------------- run
    def analyze(self, text: str, meta: dict | None = None, use_llm: bool = True) -> dict:
        if self.require_llm and not use_llm:
            raise ValueError("本系统要求使用大模型复核，不能以 use_llm=False 运行；测试请显式设置 HRG_ALLOW_DEGRADED=1。")
        if self.require_llm and not self.llm.enabled:
            raise LLMUnavailableError("大模型未配置，无法研判。")
        started = time.perf_counter()
        original = str(text or "").strip()
        if not original:
            raise ValueError("输入内容不能为空")
        if len(original) > MAX_INPUT_CHARS:
            raise ValueError(f"输入内容过长：{len(original)} 字，上限 {MAX_INPUT_CHARS} 字")
        normalized = normalize_text(original)
        meta = self._normalize_meta(meta)

        dims = self.classifier.classify(normalized, meta)
        hits = self.kb.search(normalized, top_k=max(TOP_K_EVIDENCE, 5))
        verdict = self._decide_verdict(normalized, dims, hits)
        llm_info = {
            "required": self.require_llm,
            "enabled": self.llm.enabled,
            "used": False,
            "status": "disabled" if not self.llm.enabled else "not_called",
            "model": self.llm.settings.model if self.llm.enabled else "",
        }

        if use_llm and self.llm.enabled:
            llm_started = time.perf_counter()
            llm_result = self.llm.analyze(normalized, meta, hits, self.taxonomy)
            llm_info["elapsed_ms"] = int((time.perf_counter() - llm_started) * 1000)
            llm_info.update(
                {
                    "status": llm_result.get("status"),
                    "message": llm_result.get("message", ""),
                    "model": llm_result.get("model", self.llm.settings.model),
                }
            )
            if llm_result.get("status") != "ok" and self.require_llm:
                raise LLMUnavailableError(
                    f"大模型调用失败，已拒绝降级：{llm_result.get('message') or llm_result.get('status')}"
                )
            if llm_result.get("status") == "ok":
                llm_info["used"] = True
                llm_info["verdict_suggestion"] = {
                    "label": llm_result["verdict"],
                    "confidence": llm_result["verdict_confidence"],
                }
                llm_info["comment"] = llm_result.get("comment", "")
                llm_info["dimensions"] = llm_result.get("dimensions", {})

                rule_label = verdict["label"]
                llm_label = llm_result["verdict"]
                llm_conf = float(llm_result["verdict_confidence"])
                adopt = False
                if rule_label == "存疑" and llm_label != "非健康":
                    adopt = True
                elif rule_label == "误导" and llm_label == "谣言" and llm_conf >= 0.8:
                    adopt = True
                if adopt:
                    # 只在规则不确定时让 LLM 标签参与风险；高影响标签只在
                    # LLM 明确判谣言/误导时合并，避免小模型幻觉直接抬高等级。
                    allow_high = llm_label in {"谣言", "误导"}
                    merge_dimensions(
                        dims,
                        llm_result.get("dimensions", {}),
                        self.taxonomy,
                        allow_high_impact=allow_high,
                    )
                    verdict = {
                        "label": llm_label,
                        "confidence": round(max(0.55, llm_conf), 3),
                        "source": "llm+rules",
                        "summary": llm_result.get("comment", "") or verdict["summary"],
                        "evidence_fact": verdict.get("evidence_fact"),
                    }
                else:
                    verdict["source"] = "rules+llm_review"

        c12 = DimensionResult("C12", "行业归口")
        risk = score_risk(dims, verdict, meta, self.taxonomy)
        routing, actions = route_agencies(dims, verdict, risk, self.taxonomy)
        for route in routing:
            c12.add(LabelHit(route["short"], 0.9, route["reasons"], source="rules"))
        dims["C12"] = c12.finalize()

        evidence_hits = [h for h in hits if h.match_type != "topic"]
        narrative = build_narrative(normalized, verdict, risk, dims, evidence_hits, routing, actions)
        card = build_science_card(normalized, verdict, risk, dims, evidence_hits)

        elapsed = int((time.perf_counter() - started) * 1000)
        if llm_info["used"]:
            mode = "llm+rules+rag"
        elif self.require_llm:
            mode = "llm+rules+rag"
        else:
            mode = "rules+rag (degraded)"
        case_id = uuid.uuid4().hex[:12]

        return {
            "case_id": case_id,
            "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "input": {
                "text": original,
                "char_count": len(original),
                "meta": meta,
            },
            "verdict": verdict,
            "risk": risk,
            "dimensions": {code: dim.to_public() for code, dim in dims.items()},
            "evidence": {
                "matched": [h.to_public() for h in hits if h.match_type != "topic"][:5],
                "candidates": [h.to_public() for h in hits][:5],
            },
            "routing": routing,
            "actions": actions,
            "explanation": {
                "narrative": narrative["narrative"],
                "bullets": narrative["bullets"],
                "llm_comment": llm_info.get("comment", ""),
            },
            "science_card": card,
            "llm": llm_info,
            "meta": {
                "engine": "health-rumor-guard/1.0",
                "mode": mode,
                "elapsed_ms": elapsed,
                "taxonomy_version": self.taxonomy.version,
                "knowledge_facts": len(self.kb),
                "disclaimer": DISCLAIMER,
            },
        }

    def analyze_batch(self, items: list[dict], use_llm: bool = True) -> list[dict]:
        results = []
        for item in items:
            item = item or {}
            results.append(
                self.analyze(
                    item.get("text", ""),
                    meta=item.get("meta"),
                    use_llm=bool(item.get("use_llm", use_llm)),
                )
            )
        return results


@lru_cache(maxsize=4)
def get_analyzer(require_llm: bool | None = None) -> Analyzer:
    return Analyzer(require_llm=require_llm)
