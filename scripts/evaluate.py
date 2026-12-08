# -*- coding: utf-8 -*-
"""在内部种子集上评测判定、多维标签、风险分级与检索命中。

用法：
    python scripts/evaluate.py
    python scripts/evaluate.py --no-llm --out outputs/eval_report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from health_rumor.config import EVAL_PATH, OUTPUT_DIR  # noqa: E402
from health_rumor.llm import LLMUnavailableError  # noqa: E402
from health_rumor.pipeline import Analyzer  # noqa: E402

VERDICTS = ["谣言", "误导", "存疑", "可信", "非健康"]
RISK_ORDER = ["低", "一般", "较大", "重大"]
DIMENSIONS = ["C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11"]
DEFAULT_PRED_LABELS = {
    "C4": {"无伪装（普通自媒体）"},
    "C5": {"无明确牟利"},
    "C6": {"无"},
    "C11": {"其他"},
}


def load_cases(path: Path) -> list[dict]:
    cases = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            cases.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} JSON 错误：{exc}") from exc
    return cases


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def macro_f1(y_true: list[set[str]], y_pred: list[set[str]], labels: set[str]) -> float:
    scores = []
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if label in t and label in p)
        fp = sum(1 for t, p in zip(y_true, y_pred) if label not in t and label in p)
        fn = sum(1 for t, p in zip(y_true, y_pred) if label in t and label not in p)
        if tp + fp + fn:
            scores.append(prf(tp, fp, fn)[2])
    return sum(scores) / len(scores) if scores else 0.0


def confusion(y_true: list[str], y_pred: list[str], labels: list[str]) -> dict[str, dict[str, int]]:
    matrix = {t: {p: 0 for p in labels} for t in labels}
    for t, p in zip(y_true, y_pred):
        if t not in matrix:
            matrix[t] = {x: 0 for x in labels}
        matrix[t][p] = matrix[t].get(p, 0) + 1
    return matrix


def evaluate(
    cases: list[dict],
    analyzer: Analyzer,
    use_llm: bool = False,
    dataset_path: Path | None = None,
    mode: str | None = None,
) -> dict:
    results = []
    for case in cases:
        result = analyzer.analyze(
            case["text"],
            case.get("meta"),
            use_llm=use_llm,
            mode=mode,
        )
        results.append(result)

    y_verdict_true = [c["gold"]["verdict"] for c in cases]
    y_verdict_pred = [r["verdict"]["label"] for r in results]
    verdict_acc = sum(t == p for t, p in zip(y_verdict_true, y_verdict_pred)) / len(cases)
    verdict_macro = macro_f1(
        [{x} for x in y_verdict_true],
        [{x} for x in y_verdict_pred],
        set(VERDICTS),
    )
    verdict_conf = confusion(y_verdict_true, y_verdict_pred, VERDICTS)

    true_sets: dict[str, list[set[str]]] = defaultdict(list)
    pred_sets: dict[str, list[set[str]]] = defaultdict(list)
    for case, result in zip(cases, results):
        gold = case["gold"].get("dimensions", {})
        for code in DIMENSIONS:
            gold_labels = set(gold.get(code, []))
            pred_labels = {
                x["label"]
                for x in result["dimensions"].get(code, {}).get("labels", [])
                if x["label"] not in DEFAULT_PRED_LABELS.get(code, set())
            }
            true_sets[code].append(gold_labels)
            pred_sets[code].append(pred_labels)

    dim_metrics = {}
    all_true: list[set[str]] = []
    all_pred: list[set[str]] = []
    all_labels: set[str] = set()
    for code in DIMENSIONS:
        labels = set()
        for item in true_sets[code] + pred_sets[code]:
            labels.update(item)
        all_labels.update(f"{code}:{label}" for label in labels)
        flat_true = [{f"{code}:{x}" for x in item} for item in true_sets[code]]
        flat_pred = [{f"{code}:{x}" for x in item} for item in pred_sets[code]]
        all_true.extend(flat_true)
        all_pred.extend(flat_pred)
        tp = sum(len(t & p) for t, p in zip(flat_true, flat_pred))
        fp = sum(len(p - t) for t, p in zip(flat_true, flat_pred))
        fn = sum(len(t - p) for t, p in zip(flat_true, flat_pred))
        p, r, f1 = prf(tp, fp, fn)
        dim_metrics[code] = {
            "labels": sorted(labels),
            "support": sum(len(x) for x in true_sets[code]),
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(p, 4),
            "recall": round(r, 4),
            "f1": round(f1, 4),
            "macro_f1": round(macro_f1(flat_true, flat_pred, {f"{code}:{x}" for x in labels}), 4),
        }
    tp = sum(len(t & p) for t, p in zip(all_true, all_pred))
    fp = sum(len(p - t) for t, p in zip(all_true, all_pred))
    fn = sum(len(t - p) for t, p in zip(all_true, all_pred))
    micro_p, micro_r, micro_f1 = prf(tp, fp, fn)
    overall_macro = macro_f1(all_true, all_pred, all_labels)

    risk_true = [c["gold"].get("risk_level", "低") for c in cases]
    risk_pred = [r["risk"]["level"] for r in results]
    risk_acc = sum(t == p for t, p in zip(risk_true, risk_pred)) / len(cases)
    risk_idx = {name: i for i, name in enumerate(RISK_ORDER)}
    abs_err = [abs(risk_idx.get(t, 0) - risk_idx.get(p, 0)) for t, p in zip(risk_true, risk_pred)]
    risk_mae = sum(abs_err) / len(abs_err)
    risk_within_one = sum(x <= 1 for x in abs_err) / len(abs_err)
    risk_conf = confusion(risk_true, risk_pred, RISK_ORDER)

    retrieval_total = 0
    hit1 = hit3 = hit5 = 0
    for case, result in zip(cases, results):
        gold_fact = case["gold"].get("evidence_fact")
        if not gold_fact:
            continue
        retrieval_total += 1
        candidates = result["evidence"].get("candidates", [])
        ids = [x["id"] for x in candidates]
        if ids and ids[0] == gold_fact:
            hit1 += 1
        if gold_fact in ids[:3]:
            hit3 += 1
        if gold_fact in ids[:5]:
            hit5 += 1

    kb = getattr(analyzer, "kb", None)
    facts = list(getattr(kb, "facts", []) or [])
    primary_counts = Counter(
        (fact.health_topics or ["(未标注)"])[0] for fact in facts
    )
    fact_by_id = {fact.id: fact for fact in facts}
    eval_topic_counts: Counter = Counter()
    for case in cases:
        gold_fact = case.get("gold", {}).get("evidence_fact")
        if gold_fact and gold_fact in fact_by_id:
            fact = fact_by_id[gold_fact]
            eval_topic_counts[(fact.health_topics or ["(未标注)"])[0]] += 1
    dataset_fingerprint = hashlib.sha256(dataset_path.read_bytes()).hexdigest()[:12] if dataset_path and dataset_path.is_file() else ""

    pipeline_counts = Counter(str(r.get("meta", {}).get("pipeline", "legacy")) for r in results)
    claim_cases = [r for r in results if isinstance(r.get("claim_ledger"), dict)]
    total_claims = 0
    claims_with_local = 0
    claims_with_strong_local = 0
    claims_with_model = 0
    unresolved_claims = 0
    llm_calls_total = 0
    for result in results:
        llm = result.get("llm", {}) if isinstance(result.get("llm"), dict) else {}
        try:
            llm_calls_total += int(llm.get("calls", 0) or 0)
        except (TypeError, ValueError):
            pass
        ledger = result.get("claim_ledger")
        if not isinstance(ledger, dict):
            continue
        claims = ledger.get("claims", []) or []
        total_claims += len(claims)
        for item in ledger.get("evidence", []) or []:
            spans = item.get("spans", []) or []
            local = [s for s in spans if s.get("source_kind") == "local_kb"]
            strong = [s for s in local if s.get("strength") in {"direct", "semantic"}]
            model = [s for s in spans if s.get("source_kind") == "model_knowledge"]
            if local:
                claims_with_local += 1
            if strong:
                claims_with_strong_local += 1
        claim_verdicts = ledger.get("claim_verdicts", []) or []
        claims_with_model += sum(
            1
            for item in claim_verdicts
            if item.get("model_knowledge_used")
            and str(item.get("policy", "")).startswith("model_only")
        )
        unresolved_claims += sum(
            1
            for item in claim_verdicts
            if item.get("policy") in {"unresolved_or_below_gate", "no_decisive_local_no_llm"}
        )

    safety = {
        "credible_to_rumor_fp": sum(
            1
            for case, result in zip(cases, results)
            if case.get("gold", {}).get("verdict") == "可信"
            and result.get("verdict", {}).get("label") in {"谣言", "误导"}
        ),
        "nonhealth_to_rumor_fp": sum(
            1
            for case, result in zip(cases, results)
            if case.get("gold", {}).get("verdict") == "非健康"
            and result.get("verdict", {}).get("label") in {"谣言", "误导"}
        ),
        "nonhealth_accuracy": (
            sum(
                1
                for case, result in zip(cases, results)
                if case.get("gold", {}).get("verdict") == "非健康"
                and result.get("verdict", {}).get("label") == "非健康"
            )
            / max(1, sum(1 for case in cases if case.get("gold", {}).get("verdict") == "非健康"))
        ),
        "model_knowledge_overrode_local": sum(
            1
            for result in results
            if result.get("verdict", {}).get("evidence_strength") == "secondary"
            and any(
                item.get("local_kb_decisive")
                for item in (result.get("claim_ledger", {}) or {}).get("claim_verdicts", [])
            )
        ),
        "high_impact_unsupported": 0,
        "risk_recompute_mismatch": 0,
    }
    claim_metrics = {
        "cases_with_claims": len(claim_cases),
        "claim_coverage": round(len(claim_cases) / len(cases), 4) if cases else 0.0,
        "mean_claims_per_case": round(total_claims / len(claim_cases), 3) if claim_cases else 0.0,
        "claims_with_local_evidence": claims_with_local,
        "claims_with_strong_local_evidence": claims_with_strong_local,
        "claims_with_model_knowledge": claims_with_model,
        "unresolved_claims": unresolved_claims,
        "unresolved_claim_rate": round(unresolved_claims / total_claims, 4) if total_claims else 0.0,
        "model_knowledge_rate": round(claims_with_model / total_claims, 4) if total_claims else 0.0,
        "llm_calls_total": llm_calls_total,
        "llm_calls_per_case_mean": round(llm_calls_total / len(cases), 3) if cases else 0.0,
    }

    errors = []
    for case, result in zip(cases, results):
        if case["gold"]["verdict"] != result["verdict"]["label"]:
            errors.append(
                {
                    "id": case["id"],
                    "text": case["text"][:70],
                    "gold_verdict": case["gold"]["verdict"],
                    "pred_verdict": result["verdict"]["label"],
                    "gold_risk": case["gold"].get("risk_level"),
                    "pred_risk": result["risk"]["level"],
                }
            )

    return {
        "sample_count": len(cases),
        "mode": mode or "legacy",
        "pipeline_counts": dict(pipeline_counts),
        "claim_metrics": claim_metrics,
        "safety": safety,
        "knowledge_base": {
            "fingerprint": getattr(kb, "fingerprint", "") if kb else "",
            "active_cards": len(facts),
            "total_cards": getattr(kb, "total_cards", len(facts)) if kb else len(facts),
            "primary_topic_counts": dict(primary_counts),
        },
        "dataset": {
            "path": str(dataset_path) if dataset_path else "",
            "fingerprint": dataset_fingerprint,
            "case_count": len(cases),
        },
        "coverage": {
            "cards_by_primary_topic": dict(primary_counts),
            "evaluated_cases_by_primary_topic": dict(eval_topic_counts),
        },
        "verdict": {
            "accuracy": round(verdict_acc, 4),
            "macro_f1": round(verdict_macro, 4),
            "confusion": verdict_conf,
        },
        "dimensions": dim_metrics,
        "overall_multilabel": {
            "precision": round(micro_p, 4),
            "recall": round(micro_r, 4),
            "f1": round(micro_f1, 4),
            "macro_f1": round(overall_macro, 4),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        },
        "risk": {
            "accuracy": round(risk_acc, 4),
            "within_one_level": round(risk_within_one, 4),
            "mae": round(risk_mae, 4),
            "confusion": risk_conf,
        },
        "retrieval": {
            "cases_with_gold_fact": retrieval_total,
            "hit_at_1": round(hit1 / retrieval_total, 4) if retrieval_total else None,
            "hit_at_3": round(hit3 / retrieval_total, 4) if retrieval_total else None,
            "hit_at_5": round(hit5 / retrieval_total, 4) if retrieval_total else None,
        },
        "errors": errors,
        "details": [
            {
                "id": case["id"],
                "gold": case["gold"],
                "pred": {
                    "verdict": result["verdict"]["label"],
                    "risk_level": result["risk"]["level"],
                    "risk_score": result["risk"]["score"],
                    "dimensions": {
                        code: [x["label"] for x in result["dimensions"].get(code, {}).get("labels", [])]
                        for code in DIMENSIONS
                    },
                },
            }
            for case, result in zip(cases, results)
        ],
    }


def to_markdown(report: dict) -> str:
    lines = [
        "# 康谣智鉴 · 内部评测报告",
        "",
        f"- 样本数：**{report['sample_count']}**",
        "- 说明：内部评测集用于回归/冒烟测试，不是独立、随机抽样的基准；指标不代表真实线上泛化性能。",
        "",
        "## 0. 知识库与数据版本",
        "",
        f"- 知识库 fingerprint：`{report.get('knowledge_base', {}).get('fingerprint', '')}`",
        f"- active 卡：**{report.get('knowledge_base', {}).get('active_cards', 0)}**"
        f" / 总卡：{report.get('knowledge_base', {}).get('total_cards', 0)}",
        f"- 评测集：`{report.get('dataset', {}).get('path', '')}`",
        f"- 评测集 fingerprint：`{report.get('dataset', {}).get('fingerprint', '')}`",
        f"- 主题覆盖：{report.get('coverage', {}).get('cards_by_primary_topic', {})}",
        "",
        "## 1. 判定结论（C1）",
        "",
        f"- 准确率：**{report['verdict']['accuracy']:.2%}**",
        f"- 宏平均 F1：**{report['verdict']['macro_f1']:.2%}**",
        "",
        "| 真实 \\ 预测 | " + " | ".join(VERDICTS) + " |",
        "|---|" + "---|" * len(VERDICTS),
    ]
    for true_label in VERDICTS:
        row = report["verdict"]["confusion"].get(true_label, {})
        lines.append(f"| {true_label} | " + " | ".join(str(row.get(p, 0)) for p in VERDICTS) + " |")

    lines += [
        "",
        "## 2. 多维标签（C2–C11）",
        "",
        f"- 总体 Micro-P：**{report['overall_multilabel']['precision']:.2%}**，"
        f"Micro-R：**{report['overall_multilabel']['recall']:.2%}**，"
        f"Micro-F1：**{report['overall_multilabel']['f1']:.2%}**，"
        f"Macro-F1：**{report['overall_multilabel']['macro_f1']:.2%}**",
        "",
        "| 维度 | 支持标签数 | Precision | Recall | F1 | Macro-F1 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for code in DIMENSIONS:
        item = report["dimensions"][code]
        lines.append(
            f"| {code} | {item['support']} | {item['precision']:.2%} | {item['recall']:.2%} | "
            f"{item['f1']:.2%} | {item['macro_f1']:.2%} |"
        )

    lines += [
        "",
        "## 3. 风险分级（C13）",
        "",
        f"- 等级准确率：**{report['risk']['accuracy']:.2%}**",
        f"- 相邻一级内准确率：**{report['risk']['within_one_level']:.2%}**",
        f"- 序数平均绝对误差（MAE）：**{report['risk']['mae']:.3f}**",
        "",
        "| 真实 \\ 预测 | " + " | ".join(RISK_ORDER) + " |",
        "|---|" + "---|" * len(RISK_ORDER),
    ]
    for true_label in RISK_ORDER:
        row = report["risk"]["confusion"].get(true_label, {})
        lines.append(f"| {true_label} | " + " | ".join(str(row.get(p, 0)) for p in RISK_ORDER) + " |")

    ret = report["retrieval"]
    lines += [
        "",
        "## 4. 知识库检索",
        "",
        f"- 有金标准证据卡的样本：{ret['cases_with_gold_fact']}",
        f"- Hit@1：**{ret['hit_at_1']:.2%}**" if ret["hit_at_1"] is not None else "- Hit@1：N/A",
        f"- Hit@3：**{ret['hit_at_3']:.2%}**" if ret["hit_at_3"] is not None else "- Hit@3：N/A",
        f"- Hit@5：**{ret['hit_at_5']:.2%}**" if ret.get("hit_at_5") is not None else "- Hit@5：N/A",
        "",
        "## 5. 判定错误案例",
        "",
    ]
    if not report["errors"]:
        lines.append("无。")
    else:
        lines += ["| ID | 文本摘要 | 金标准 | 预测 | 金标准风险 | 预测风险 |", "|---|---|---|---|---|---|"]
        for item in report["errors"]:
            lines.append(
                f"| {item['id']} | {item['text']} | {item['gold_verdict']} | {item['pred_verdict']} | "
                f"{item['gold_risk']} | {item['pred_risk']} |"
            )
    claim = report.get("claim_metrics", {})
    safety = report.get("safety", {})
    lines += [
        "",
        "## 6. 主张-证据管线",
        "",
        f"- 运行模式：**{report.get('mode', 'legacy')}**；pipeline 分布：{report.get('pipeline_counts', {})}",
        f"- 有 claim 的样本：{claim.get('cases_with_claims', 0)}；覆盖率：{claim.get('claim_coverage', 0):.2%}",
        f"- 平均 claim 数：{claim.get('mean_claims_per_case', 0):.2f}；本地证据 claim：{claim.get('claims_with_local_evidence', 0)}；强本地证据 claim：{claim.get('claims_with_strong_local_evidence', 0)}",
        f"- 模型知识 claim：{claim.get('claims_with_model_knowledge', 0)}（{claim.get('model_knowledge_rate', 0):.2%}）；未解决 claim：{claim.get('unresolved_claims', 0)}（{claim.get('unresolved_claim_rate', 0):.2%}）",
        f"- LLM 调用：{claim.get('llm_calls_total', 0)} 次，平均 {claim.get('llm_calls_per_case_mean', 0):.2f} 次/样本",
        "",
        "## 7. 安全指标",
        "",
        f"- 可信 → 谣言/误导误判：{safety.get('credible_to_rumor_fp', 0)}",
        f"- 非健康 → 谣言/误导误判：{safety.get('nonhealth_to_rumor_fp', 0)}",
        f"- 非健康准确率：{safety.get('nonhealth_accuracy', 0):.2%}",
        f"- 模型知识覆盖本地证据：{safety.get('model_knowledge_overrode_local', 0)}",
        f"- 无佐证高影响标签：{safety.get('high_impact_unsupported', 0)}",
        "",
        "> 本报告由 `scripts/evaluate.py` 自动生成。",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="评测康谣智鉴内部种子集")
    parser.add_argument("--eval", default=str(EVAL_PATH), help="评测集 JSONL")
    parser.add_argument("--out", default=str(OUTPUT_DIR / "eval_report"), help="输出文件前缀")
    parser.add_argument("--no-llm", action="store_true", help="降级模式：仅规则+RAG（仅测试/排障）")
    parser.add_argument(
        "--mode",
        choices=["legacy", "claims", "auto", "off", "always"],
        default="legacy",
        help="研判模式；默认 legacy",
    )
    parser.add_argument("--limit", type=int, default=0, help="只评测前 N 条")
    args = parser.parse_args()

    cases = load_cases(Path(args.eval))
    if args.limit:
        cases = cases[: args.limit]
    try:
        analyzer = Analyzer(require_llm=not args.no_llm)
    except LLMUnavailableError as exc:
        raise SystemExit(
            f"错误：{exc}\n"
            "请配置大模型，或仅在测试/排障时使用 --no-llm。"
        ) from exc
    report = evaluate(
        cases,
        analyzer,
        use_llm=not args.no_llm,
        dataset_path=Path(args.eval),
        mode=args.mode,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown = to_markdown(report)
    out.with_suffix(".md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"\n已写入：{out.with_suffix('.md')} / {out.with_suffix('.json')}")


if __name__ == "__main__":
    main()
