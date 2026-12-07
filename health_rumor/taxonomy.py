# -*- coding: utf-8 -*-
"""C1-C13 分类体系加载与查询。"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .config import TAXONOMY_PATH


@dataclass
class LabelDef:
    label: str
    points: int = 0
    definition: str = ""
    signals: list[str] = field(default_factory=list)


@dataclass
class Dimension:
    code: str
    name: str
    question: str
    labels: list[LabelDef]
    multi: bool = True
    max_points: int = 0

    def label(self, name: str) -> LabelDef | None:
        for item in self.labels:
            if item.label == name:
                return item
        return None

    @property
    def label_names(self) -> list[str]:
        return [item.label for item in self.labels]


@dataclass
class Taxonomy:
    version: str
    updated: str
    title: str
    verdict_labels: list[dict]
    dimensions: list[Dimension]
    risk: dict
    meta: dict
    raw: dict

    def dimension(self, code: str) -> Dimension:
        for item in self.dimensions:
            if item.code == code:
                return item
        raise KeyError(f"未知维度：{code}")

    def label_points(self, code: str, label: str) -> int:
        dim = self.dimension(code)
        item = dim.label(label)
        return item.points if item else 0

    def valid_labels(self, code: str) -> set[str]:
        return set(self.dimension(code).label_names)

    def platform_labels(self, platform: str) -> list[str]:
        return list(self.meta.get("platforms", {}).get(platform, []))

    def technique_label(self, technique: str) -> str | None:
        return self.meta.get("techniques", {}).get(technique)

    @property
    def verdict_names(self) -> list[str]:
        return [x["label"] for x in self.verdict_labels]

    @property
    def risk_levels(self) -> list[dict]:
        return sorted(self.risk.get("levels", []), key=lambda x: x.get("min", 0), reverse=True)

    def risk_level(self, score: float) -> dict:
        for level in self.risk_levels:
            if score >= level.get("min", 0):
                return level
        return self.risk_levels[-1]

    def brief(self) -> str:
        """给 LLM 的分类体系简表。"""
        lines = []
        for dim in self.dimensions:
            labels = "、".join(dim.label_names)
            lines.append(f"{dim.code} {dim.name}（{dim.question}）：{labels}")
        lines.append("C13 风险等级：重大、较大、一般、低")
        return "\n".join(lines)

    def public_dict(self) -> dict:
        """给前端 /api/taxonomy 的轻量结构。"""
        return {
            "version": self.version,
            "updated": self.updated,
            "title": self.title,
            "verdict": {
                "code": "C1",
                "name": "判定结论",
                "labels": self.verdict_labels,
            },
            "dimensions": [
                {
                    "code": d.code,
                    "name": d.name,
                    "question": d.question,
                    "multi": d.multi,
                    "max_points": d.max_points,
                    "labels": [
                        {"label": x.label, "points": x.points, "definition": x.definition}
                        for x in d.labels
                    ],
                }
                for d in self.dimensions
            ],
            "risk_levels": self.risk_levels,
            "meta": self.meta,
        }


def _validate(raw: dict) -> None:
    if "dimensions" not in raw or not raw["dimensions"]:
        raise ValueError("taxonomy.json 缺少 dimensions")
    required = {"code", "name", "labels"}
    seen = set()
    for dim in raw["dimensions"]:
        missing = required - set(dim)
        if missing:
            raise ValueError(f"维度 {dim.get('code')} 缺字段：{missing}")
        if dim["code"] in seen:
            raise ValueError(f"维度编码重复：{dim['code']}")
        seen.add(dim["code"])
        labels = [x["label"] for x in dim["labels"]]
        if len(labels) != len(set(labels)):
            raise ValueError(f"维度 {dim['code']} 标签重复")
        if not labels:
            raise ValueError(f"维度 {dim['code']} 无标签")
    for item in raw.get("verdict", {}).get("labels", []):
        if "label" not in item:
            raise ValueError("verdict 标签缺 label 字段")


@lru_cache(maxsize=4)
def load_taxonomy(path: str | Path = TAXONOMY_PATH) -> Taxonomy:
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    _validate(raw)
    dims = [
        Dimension(
            code=d["code"],
            name=d["name"],
            question=d.get("question", ""),
            multi=bool(d.get("multi", True)),
            max_points=int(d.get("max_points", 0)),
            labels=[
                LabelDef(
                    label=x["label"],
                    points=int(x.get("points", 0)),
                    definition=x.get("definition", ""),
                    signals=list(x.get("signals", [])),
                )
                for x in d["labels"]
            ],
        )
        for d in raw["dimensions"]
    ]
    return Taxonomy(
        version=raw.get("version", "unknown"),
        updated=raw.get("updated", ""),
        title=raw.get("title", ""),
        verdict_labels=list(raw.get("verdict", {}).get("labels", [])),
        dimensions=dims,
        risk=raw.get("risk", {}),
        meta=raw.get("meta", {}),
        raw=raw,
    )
