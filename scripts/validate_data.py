# -*- coding: utf-8 -*-
"""校验分类体系、知识库、示例与评测集的一致性。

运行：
    python scripts/validate_data.py
    python scripts/validate_data.py --strict
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from health_rumor.config import FACTS_PATH  # noqa: E402
from health_rumor.kb_schema import (  # noqa: E402
    Issue,
    check_eval_false_positives,
    check_guard_corpus,
    discover_eval_files,
    load_health_topics,
    read_jsonl,
    validate_eval_file,
    validate_fact_file,
)
from health_rumor.retrieval import KnowledgeBase  # noqa: E402
from health_rumor.taxonomy import load_taxonomy  # noqa: E402

DATA = ROOT / "data"
EVAL_DIR = DATA / "eval"
GUARD_PATH = DATA / "knowledge" / "guard_cases.jsonl"
REQUIRED_EVAL_FILES = {
    "eval_set.jsonl",
    "heldout_set.jsonl",
    "test_set.jsonl",
    "phase2_heldout.jsonl",
    "phase2b_heldout.jsonl",
}


def _print_issues(issues: list[Issue], *, prefix: str = "") -> None:
    for item in issues:
        print(f"{prefix}[{item.level}] {item.message}")


def main() -> None:
    parser = argparse.ArgumentParser(description="校验分类体系、知识库、示例与评测集")
    parser.add_argument("--facts", default=str(FACTS_PATH), help="知识卡 JSONL")
    parser.add_argument("--eval-dir", default=str(EVAL_DIR), help="评测集目录")
    parser.add_argument("--strict", action="store_true", help="警告也视为失败")
    args = parser.parse_args()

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

    catalog = load_health_topics()
    c11_labels = taxonomy.valid_labels("C11")
    c10_labels = taxonomy.valid_labels("C10")
    fact_report = validate_fact_file(
        args.facts,
        catalog=catalog,
        c11_labels=c11_labels,
        c10_labels=c10_labels,
    )
    for item in fact_report.issues:
        if item.level == "error":
            errors.append(item.message)
        else:
            warnings.append(item.message)
    active_count = len(fact_report.active_rows)
    print(f"知识库：{active_count} 张有效卡 / {len(fact_report.rows)} 张总卡")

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

    eval_files = discover_eval_files(args.eval_dir)
    found_names = {path.name for path in eval_files}
    for name in sorted(REQUIRED_EVAL_FILES - found_names):
        errors.append(f"缺少必需评测文件：{name}")
    facts_by_id = {row["id"]: row for row in fact_report.active_rows}
    all_eval_rows: dict[str, list[dict]] = {}
    seen_case_ids: dict[str, str] = {}
    for path in eval_files:
        try:
            rows = read_jsonl(path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        all_eval_rows[path.name] = rows
        for item in rows:
            cid = str(item.get("id", ""))
            if cid in seen_case_ids and seen_case_ids[cid] != path.name:
                warnings.append(f"评测 id 跨文件重复：{cid}（{seen_case_ids[cid]} / {path.name}）")
            seen_case_ids.setdefault(cid, path.name)
        eval_issues = validate_eval_file(path, facts_by_id=facts_by_id, taxonomy=taxonomy)
        for item in eval_issues:
            if item.level == "error":
                errors.append(item.message)
            else:
                warnings.append(item.message)
        print(f"评测集 {path.name}：{len(rows)} 条")

    if GUARD_PATH.is_file():
        try:
            guard_cases = read_jsonl(GUARD_PATH)
            kb = KnowledgeBase(args.facts)
            for item in check_guard_corpus(kb, guard_cases):
                if item.level == "error":
                    errors.append(item.message)
                else:
                    warnings.append(item.message)
            for name, rows in all_eval_rows.items():
                if name in {"phase1_heldout.jsonl", "phase2_heldout.jsonl", "phase2b_heldout.jsonl"}:
                    continue
                for item in check_eval_false_positives(kb, rows):
                    if item.level == "error":
                        errors.append(item.message)
                    else:
                        warnings.append(item.message)
            print(f"Guard 语料：{len(guard_cases)} 条")
        except ValueError as exc:
            errors.append(f"Guard 检查失败：{exc}")
    else:
        warnings.append(f"缺少 Guard 语料：{GUARD_PATH}")

    for warning in warnings:
        print(f"[警告] {warning}")
    if errors or (args.strict and warnings):
        print("\n校验失败：")
        for error in errors:
            print(f"  - {error}")
        if args.strict:
            for warning in warnings:
                print(f"  - [warning-as-error] {warning}")
        raise SystemExit(1)
    print("\n校验通过。")


if __name__ == "__main__":
    main()
