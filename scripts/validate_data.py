# -*- coding: utf-8 -*-
"""校验分类体系、知识库、示例与评测集的一致性。

运行：
    python scripts/validate_data.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from health_rumor.taxonomy import load_taxonomy  # noqa: E402

DATA = ROOT / "data"
EVAL_FILES = [
    DATA / "eval" / "eval_set.jsonl",
    DATA / "eval" / "heldout_set.jsonl",
    DATA / "eval" / "test_set.jsonl",
]


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} JSON 错误：{exc}") from exc
    return rows


def main() -> None:
    errors: list[str] = []
    warnings: list[str] = []

    taxonomy = load_taxonomy()
    codes = [x.code for x in taxonomy.dimensions]
    if codes != [f"C{i}" for i in range(2, 13)]:
        errors.append(f"维度编码应为 C2-C12，实际为 {codes}")
    for dim in taxonomy.dimensions:
        for label in dim.labels:
            for signal in label.signals:
                try:
                    re.compile(signal)
                except re.error as exc:
                    errors.append(f"{dim.code}/{label.label} 信号正则错误：{signal} ({exc})")
    print(f"分类体系：{len(taxonomy.dimensions)} 个维度，{sum(len(d.labels) for d in taxonomy.dimensions)} 个标签")

    facts = read_jsonl(DATA / "knowledge" / "facts.jsonl")
    ids = set()
    for fact in facts:
        fid = fact.get("id")
        if not fid:
            errors.append("存在缺少 id 的知识卡")
            continue
        if fid in ids:
            errors.append(f"知识卡 id 重复：{fid}")
        ids.add(fid)
        for key in ("title", "fact", "explanation", "misinfo_patterns", "support_patterns", "sources"):
            if key not in fact:
                errors.append(f"{fid} 缺少字段 {key}")
        for pat in fact.get("misinfo_patterns", []) + fact.get("support_patterns", []):
            try:
                re.compile(pat)
            except re.error as exc:
                errors.append(f"{fid} 正则错误：{pat} ({exc})")
        if not fact.get("sources"):
            warnings.append(f"{fid} 没有参考来源")
    print(f"知识库：{len(facts)} 张事实卡")

    samples = read_jsonl(DATA / "samples" / "cases.jsonl")
    sample_ids = set()
    for item in samples:
        sid = item.get("id")
        if sid in sample_ids:
            errors.append(f"示例 id 重复：{sid}")
        sample_ids.add(sid)
        if not item.get("text"):
            errors.append(f"示例 {sid} 缺少 text")
        platform = (item.get("meta") or {}).get("platform")
        if platform and platform not in taxonomy.meta.get("platforms", {}):
            errors.append(f"示例 {sid} 平台未登记：{platform}")
    print(f"示例：{len(samples)} 条")

    for path in EVAL_FILES:
        if not path.is_file():
            warnings.append(f"评测文件不存在：{path}")
            continue
        rows = read_jsonl(path)
        for item in rows:
            gold = item.get("gold", {})
            if gold.get("verdict") not in taxonomy.verdict_names:
                errors.append(f"{path.name}/{item.get('id')} verdict 非法：{gold.get('verdict')}")
            if gold.get("risk_level") not in {x["label"] for x in taxonomy.risk_levels}:
                errors.append(f"{path.name}/{item.get('id')} risk_level 非法：{gold.get('risk_level')}")
            for code, labels in gold.get("dimensions", {}).items():
                if code not in codes:
                    errors.append(f"{path.name}/{item.get('id')} 维度非法：{code}")
                    continue
                valid = taxonomy.valid_labels(code)
                for label in labels:
                    if label not in valid:
                        errors.append(f"{path.name}/{item.get('id')} {code} 标签非法：{label}")
            fact_id = gold.get("evidence_fact")
            if fact_id and fact_id not in ids:
                errors.append(f"{path.name}/{item.get('id')} evidence_fact 不存在：{fact_id}")
        print(f"评测集 {path.name}：{len(rows)} 条")

    for warning in warnings:
        print(f"[警告] {warning}")
    if errors:
        print("\n校验失败：")
        for error in errors:
            print(f"  - {error}")
        raise SystemExit(1)
    print("\n校验通过。")


if __name__ == "__main__":
    main()
