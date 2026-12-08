# -*- coding: utf-8 -*-
"""知识库覆盖率、去重、复核与评测覆盖报告。

用法：
    python scripts/kb_report.py
    python scripts/kb_report.py --out docs/reports/kb_report.md --min-active 80
    python scripts/kb_report.py --strict-target
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from health_rumor.config import FACTS_PATH  # noqa: E402
from health_rumor.kb_schema import (  # noqa: E402
    discover_eval_files,
    load_health_topics,
    read_jsonl,
    validate_fact_file,
)
from health_rumor.taxonomy import load_taxonomy  # noqa: E402

DATA = ROOT / "data"


def _months_ago(value: str, today: date) -> int | None:
    if not value:
        return None
    try:
        if len(value) == 7:
            dt = datetime.strptime(value, "%Y-%m")
        else:
            dt = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    return (today.year - dt.year) * 12 + (today.month - dt.month)


def build_report(
    facts_path: Path,
    eval_dir: Path,
    *,
    today: date | None = None,
    stale_months: int = 18,
) -> dict:
    today = today or date.today()
    catalog = load_health_topics()
    taxonomy = load_taxonomy()
    report = validate_fact_file(
        facts_path,
        catalog=catalog,
        c11_labels=taxonomy.valid_labels("C11"),
        c10_labels=taxonomy.valid_labels("C10"),
        today=today,
    )
    rows = report.rows
    active = [row for row in rows if row.get("status", "active") == "active"]
    draft = [row for row in rows if row.get("status") == "draft"]
    retired = [row for row in rows if row.get("status") == "retired"]

    primary_counts = Counter(
        (row.get("health_topics") or ["(未标注)"])[0] for row in active
    )
    secondary_counts = Counter(
        topic for row in active for topic in (row.get("health_topics") or [])[1:]
    )
    c11_counts = Counter(
        label for row in active for label in (row.get("topic") or [])
    )
    risk_tag_counts = Counter(
        label for row in active for label in (row.get("risk_tags") or [])
    )
    targets = catalog.targets
    gaps = {
        topic: targets.get(topic, 0) - primary_counts.get(topic, 0)
        for topic in targets
        if primary_counts.get(topic, 0) < targets.get(topic, 0)
    }

    missing_health_topics = [row.get("id") for row in active if not row.get("health_topics")]
    missing_reviewed = [row.get("id") for row in active if not row.get("reviewed_at")]
    stale = []
    for row in active:
        months = _months_ago(str(row.get("updated", "")), today)
        if months is not None and months > stale_months:
            stale.append((row.get("id"), row.get("updated"), months))
    source_types: Counter = Counter()
    missing_source_type = 0
    missing_accessed = 0
    unknown_domains: Counter = Counter()
    for row in active:
        sources = row.get("sources") if isinstance(row.get("sources"), list) else []
        if not any(isinstance(src, dict) and src.get("source_type") for src in sources):
            missing_source_type += 1
        if not any(isinstance(src, dict) and src.get("accessed") for src in sources):
            missing_accessed += 1
        for src in sources:
            if not isinstance(src, dict):
                continue
            source_types[str(src.get("source_type") or "(未标注)")] += 1
            domain = str(src.get("url", "")).split("/")[2] if "://" in str(src.get("url", "")) else ""
            if domain:
                unknown_domains[domain] += 1

    eval_files = discover_eval_files(eval_dir)
    eval_rows: dict[str, list[dict]] = {}
    eval_topics: Counter = Counter()
    eval_verdicts: Counter = Counter()
    eval_pinned = 0
    for path in eval_files:
        try:
            items = read_jsonl(path)
        except ValueError:
            continue
        eval_rows[path.name] = items
        for item in items:
            gold = item.get("gold", {}) if isinstance(item, dict) else {}
            eval_verdicts[str(gold.get("verdict", "?"))] += 1
            fact_id = gold.get("evidence_fact")
            if fact_id:
                eval_pinned += 1
                fact = next((row for row in active if row.get("id") == fact_id), None)
                if fact:
                    eval_topics[(fact.get("health_topics") or ["(未标注)"])[0]] += 1

    issues = [str(item) for item in report.issues]
    fingerprint = hashlib.sha256(facts_path.read_bytes()).hexdigest()[:12]
    return {
        "facts_path": str(facts_path),
        "fingerprint": fingerprint,
        "total": len(rows),
        "active": len(active),
        "draft": len(draft),
        "retired": len(retired),
        "primary_counts": dict(primary_counts),
        "secondary_counts": dict(secondary_counts),
        "c11_counts": dict(c11_counts),
        "risk_tag_counts": dict(risk_tag_counts),
        "targets": targets,
        "gaps": gaps,
        "missing_health_topics": missing_health_topics,
        "missing_reviewed": missing_reviewed,
        "stale": stale,
        "source_types": dict(source_types),
        "missing_source_type": missing_source_type,
        "missing_accessed": missing_accessed,
        "unknown_domains": dict(unknown_domains.most_common(10)),
        "eval_files": {name: len(items) for name, items in eval_rows.items()},
        "eval_verdicts": dict(eval_verdicts),
        "eval_pinned": eval_pinned,
        "eval_topics": dict(eval_topics),
        "issues": issues,
    }


def to_markdown(report: dict) -> str:
    lines = [
        "# 知识库覆盖率与质量报告",
        "",
        f"- 文件：`{report['facts_path']}`",
        f"- KB fingerprint：`{report['fingerprint']}`",
        f"- 总卡数：**{report['total']}**（active **{report['active']}** / draft {report['draft']} / retired {report['retired']}）",
        "",
        "## 1. 健康主题覆盖",
        "",
        "| 主题 | 当前 | 目标 | 缺口 |",
        "|---|---:|---:|---:|",
    ]
    for topic, target in report["targets"].items():
        current = report["primary_counts"].get(topic, 0)
        gap = max(0, target - current)
        lines.append(f"| {topic} | {current} | {target} | {gap if gap else '—'} |")
    lines += [
        "",
        f"- 未标注健康主题的 active 卡：{len(report['missing_health_topics'])} 张"
        + (f"（{', '.join(report['missing_health_topics'][:10])}）" if report["missing_health_topics"] else ""),
        f"- 次主题分布：{report['secondary_counts'] or '无'}",
        "",
        "## 2. C11 行业与风险标签",
        "",
        f"- C11：{report['c11_counts']}",
        f"- risk_tags：{report['risk_tag_counts']}",
        "",
        "## 3. 质量与复核",
        "",
        f"- 缺少 reviewed_at：{len(report['missing_reviewed'])} 张",
        f"- 超过 18 个月未更新：{len(report['stale'])} 张"
        + (f"（{', '.join(str(x[0]) for x in report['stale'][:10])}）" if report["stale"] else ""),
        f"- 来源类型：{report['source_types']}",
        f"- 缺少 source_type：{report['missing_source_type']} 张；缺少 accessed：{report['missing_accessed']} 张",
        f"- 高频来源域名：{report['unknown_domains']}",
        "",
        "## 4. 评测覆盖",
        "",
        "| 文件 | 条数 |",
        "|---|---:|",
    ]
    for name, count in report["eval_files"].items():
        lines.append(f"| {name} | {count} |")
    lines += [
        "",
        f"- 评测 verdict 分布：{report['eval_verdicts']}",
        f"- 带 evidence_fact 的样本：{report['eval_pinned']}",
        f"- 按证据卡主主题覆盖：{report['eval_topics']}",
        "",
        "## 5. 校验问题",
        "",
    ]
    if report["issues"]:
        lines += [f"- {item}" for item in report["issues"][:100]]
        if len(report["issues"]) > 100:
            lines.append(f"- ……其余 {len(report['issues']) - 100} 条省略")
    else:
        lines.append("无。")
    lines += ["", "> 本报告由 `scripts/kb_report.py` 自动生成。"]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="知识库覆盖率、去重、复核与评测覆盖报告")
    parser.add_argument("--facts", default=str(FACTS_PATH), help="知识卡 JSONL")
    parser.add_argument("--eval-dir", default=str(DATA / "eval"), help="评测集目录")
    parser.add_argument("--out", default="", help="输出 Markdown 路径；默认打印")
    parser.add_argument("--min-active", type=int, default=0, help="要求的最少 active 卡数")
    parser.add_argument("--strict-target", action="store_true", help="主题缺口非零时失败")
    parser.add_argument("--stale-months", type=int, default=18, help="复核/更新超期月数")
    args = parser.parse_args()

    report = build_report(
        Path(args.facts),
        Path(args.eval_dir),
        stale_months=args.stale_months,
    )
    markdown = to_markdown(report)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(markdown, encoding="utf-8")
        print(f"已写入：{out}")
    else:
        print(markdown)

    failed = False
    if report["active"] < args.min_active:
        print(f"失败：active 卡数 {report['active']} < {args.min_active}", file=sys.stderr)
        failed = True
    if args.strict_target and report["gaps"]:
        print(f"失败：仍有主题缺口：{report['gaps']}", file=sys.stderr)
        failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
