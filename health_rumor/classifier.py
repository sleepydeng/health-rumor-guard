# -*- coding: utf-8 -*-
"""C2-C12 多标签规则分类器。

规则引擎负责“可审计”的标签召回；大模型（可选）负责语义补充。
最终风险评分只消费经过校验的标签，避免模型直接决定处置等级。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .taxonomy import Taxonomy
from .text import (
    is_debunking_sentence,
    is_health_related,
    is_negated,
    is_question_context,
    normalize_text,
)

DEFAULT_LABELS = {
    "C4": "无伪装（普通自媒体）",
    "C5": "无明确牟利",
    "C6": "无",
    "C9": "普通大众",
    "C11": "其他",
}


@dataclass
class LabelHit:
    label: str
    confidence: float
    evidence: list[str] = field(default_factory=list)
    source: str = "rules"

    def to_public(self) -> dict:
        return {
            "label": self.label,
            "confidence": round(self.confidence, 3),
            "evidence": self.evidence[:5],
            "source": self.source,
        }


@dataclass
class DimensionResult:
    code: str
    name: str
    labels: list[LabelHit] = field(default_factory=list)
    confidence: float = 0.0

    def add(self, hit: LabelHit) -> None:
        for existing in self.labels:
            if existing.label == hit.label:
                if hit.confidence > existing.confidence:
                    existing.confidence = hit.confidence
                    existing.source = hit.source
                for span in hit.evidence:
                    if span and span not in existing.evidence and len(existing.evidence) < 5:
                        existing.evidence.append(span)
                return
        self.labels.append(hit)

    def has(self, label: str) -> bool:
        return any(x.label == label for x in self.labels)

    @property
    def label_names(self) -> list[str]:
        return [x.label for x in self.labels]

    def finalize(self) -> "DimensionResult":
        self.labels.sort(key=lambda x: (-x.confidence, x.label))
        self.confidence = max((x.confidence for x in self.labels), default=0.0)
        return self

    def to_public(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "labels": [x.to_public() for x in self.labels],
            "confidence": round(self.confidence, 3),
        }


class RuleClassifier:
    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        self._rules: dict[str, list[tuple[str, re.Pattern]]] = {}
        for dim in taxonomy.dimensions:
            if dim.code == "C12":
                continue
            rules: list[tuple[str, re.Pattern]] = []
            for label in dim.labels:
                # C11 行业标签没有风险分值，但同样需要参与分类；
                # 无信号的默认标签自然会被跳过。
                for signal in label.signals:
                    rules.append((label.label, re.compile(signal)))
            self._rules[dim.code] = rules

    def _text_hits(self, text: str, code: str, filter_context: bool = True) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for label, pattern in self._rules.get(code, []):
            for match in pattern.finditer(text):
                start, end = match.span()
                if filter_context:
                    if is_question_context(text, start, end):
                        continue
                    if is_negated(text, start):
                        continue
                    if is_debunking_sentence(text, start):
                        continue
                found.setdefault(label, [])
                span = match.group(0)
                if span not in found[label] and len(found[label]) < 5:
                    found[label].append(span)
        return found

    @staticmethod
    def _confidence(matches: list[str]) -> float:
        if not matches:
            return 0.0
        distinct_chars = sum(len(x) for x in matches)
        return min(0.95, 0.58 + 0.07 * (len(matches) - 1) + min(0.12, distinct_chars / 200.0))

    def classify(self, text: str, meta: dict | None = None) -> dict[str, DimensionResult]:
        text = normalize_text(text)
        meta = meta or {}
        results: dict[str, DimensionResult] = {
            dim.code: DimensionResult(dim.code, dim.name)
            for dim in self.taxonomy.dimensions
            if dim.code != "C12"
        }

        for code, dim in results.items():
            if code == "C11":
                continue  # 行业维度稍后按命中数排序
            for label, matches in self._text_hits(text, code).items():
                dim.add(LabelHit(label=label, confidence=self._confidence(matches), evidence=matches))

        # ---- 元数据：技术、平台、账号数、受众 ----
        c6 = results["C6"]
        for technique in meta.get("techniques", []) or []:
            label = self.taxonomy.technique_label(technique)
            if label:
                c6.add(LabelHit(label, 0.96, [f"用户标注：{technique}"], source="metadata"))

        c7 = results["C7"]
        platform = str(meta.get("platform", "") or "")
        for label in self.taxonomy.platform_labels(platform):
            c7.add(LabelHit(label, 0.9, [f"发布平台：{platform}"], source="metadata"))
        accounts = int(meta.get("account_count", 1) or 1)
        if accounts >= 3:
            c7.add(LabelHit("矩阵账号批量分发", 0.9, [f"关联账号数：{accounts}"], source="metadata"))

        c9 = results["C9"]
        for audience in meta.get("declared_audience", []) or []:
            if audience in self.taxonomy.valid_labels("C9"):
                c9.add(LabelHit(audience, 0.9, [f"用户标注受众：{audience}"], source="metadata"))

        # ---- 跨维度逻辑推断：把“行为诱导 + 易感人群”落到危害后果 ----
        c3_labels = set(results["C3"].label_names)
        c4_labels = set(results["C4"].label_names)
        c5_labels = set(results["C5"].label_names)
        c8_labels = set(results["C8"].label_names)
        c9_labels = set(c9.label_names)
        c10 = results["C10"]
        if "诱导停药换药" in c3_labels and c9_labels & {"慢性病患者", "肿瘤患者"}:
            c10.add(LabelHit(
                "延误诊疗停药恶化", 0.86,
                ["停药/换药建议叠加慢性病或肿瘤人群"], source="inference",
            ))
        if "诱导购买商品" in c3_labels and (c5_labels - {"无明确牟利"}):
            c10.add(LabelHit(
                "群众财产损失", 0.78,
                ["购买诱导叠加商品带货/私域转化"], source="inference",
            ))
        if "冒用名人" in c4_labels and "名人权威肖像语录访谈背书" in c8_labels:
            c10.add(LabelHit(
                "侵害被冒用名人名誉信誉", 0.8,
                ["冒用名人叠加权威背书"], source="inference",
            ))

        # ---- 行业维度：按命中强度排序，最多保留 3 个 ----
        c11 = results["C11"]
        industry_hits = self._text_hits(text, "C11", filter_context=False)
        for label, matches in sorted(industry_hits.items(), key=lambda x: -len(x[1]))[:3]:
            c11.add(LabelHit(label, self._confidence(matches), evidence=matches))

        # ---- 默认标签 / 补全 ----
        if not results["C4"].labels:
            results["C4"].add(LabelHit(DEFAULT_LABELS["C4"], 0.6, ["未发现冒用或伪造身份线索"]))
        if not results["C5"].labels:
            results["C5"].add(LabelHit(DEFAULT_LABELS["C5"], 0.6, ["未发现商品、广告或付费服务线索"]))
        if not results["C6"].labels:
            results["C6"].add(LabelHit(DEFAULT_LABELS["C6"], 0.6, ["未发现 AI 生成或后期伪造线索"]))
        if not results["C9"].labels and is_health_related(text):
            results["C9"].add(LabelHit(DEFAULT_LABELS["C9"], 0.5, ["面向一般公众"]))
        if not results["C11"].labels:
            results["C11"].add(LabelHit(DEFAULT_LABELS["C11"], 0.5, ["未识别到明确行业"]))

        return {code: item.finalize() for code, item in results.items()}

    def classify_summary(self, results: dict[str, DimensionResult]) -> dict[str, list[str]]:
        return {code: item.label_names for code, item in results.items()}
