# -*- coding: utf-8 -*-
"""康谣智鉴命令行工具。

示例：
    python cli.py analyze --text "高血压不用吃药，拍打就能根治"
    python cli.py analyze --text "..." --platform 抖音 --accounts 12 --views 2300000 --json
    python cli.py batch --file data/samples/cases.jsonl --out outputs/batch.json
    python cli.py serve --port 8000
    python cli.py knowledge --query 高血压
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from health_rumor.api import run_server
from health_rumor.config import SAMPLES_PATH
from health_rumor.llm import LLMUnavailableError
from health_rumor.pipeline import get_analyzer


def _setup_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _meta(args: argparse.Namespace) -> dict:
    return {
        "platform": args.platform,
        "account_count": args.accounts,
        "views": args.views,
        "techniques": args.technique or [],
        "declared_audience": args.audience or [],
    }


def _print_result(result: dict, full_json: bool = False) -> None:
    if full_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    verdict = result["verdict"]
    risk = result["risk"]
    print("=" * 64)
    print(f"案件编号：{result['case_id']}    用时：{result['meta']['elapsed_ms']} ms")
    print(f"判定结论：{verdict['label']}（置信度 {verdict['confidence']:.0%}，来源 {verdict['source']}）")
    print(f"风险等级：{risk['level']}    评分：{risk['score']}/100    置信度：{risk['confidence']}")
    print(f"处置响应：{risk['response']}")
    print("-" * 64)
    for code in ["C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10", "C11", "C12"]:
        dim = result["dimensions"].get(code)
        if not dim or not dim["labels"]:
            continue
        labels = "、".join(x["label"] for x in dim["labels"])
        print(f"{code} {dim['name']}：{labels}")
    print("-" * 64)
    print("研判说明：")
    for bullet in result["explanation"]["bullets"][:6]:
        print(f"  • {bullet}")
    print("-" * 64)
    print(result["science_card"]["markdown"])
    print("=" * 64)


def _load_items(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("items", [])
        if not isinstance(data, list):
            raise ValueError("JSON 文件应为数组，或包含 items 数组")
        return data
    items = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} JSON 解析失败：{exc}") from exc
    return items


def cmd_analyze(args: argparse.Namespace) -> None:
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        text = args.text or ""
    analyzer = get_analyzer(require_llm=False if args.no_llm else None)
    result = analyzer.analyze(
        text,
        _meta(args),
        use_llm=not args.no_llm,
        mode=getattr(args, "mode", None),
    )
    _print_result(result, full_json=args.json)


def cmd_batch(args: argparse.Namespace) -> None:
    path = Path(args.file)
    items = _load_items(path)
    if not items:
        raise SystemExit("输入文件没有可分析的内容")
    analyzer = get_analyzer(require_llm=False if args.no_llm else None)
    results = analyzer.analyze_batch(
        items,
        use_llm=not args.no_llm,
        mode=getattr(args, "mode", None),
    )
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已写入 {out}（{len(results)} 条）")
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    print(f"{'ID':<8}{'判定':<8}{'风险':<8}{'分数':<6}标题/摘要")
    print("-" * 78)
    for item, result in zip(items, results):
        title = str(item.get("title") or item.get("text", ""))[:28]
        print(f"{str(item.get('id', '-'))[:7]:<8}{result['verdict']['label']:<8}{result['risk']['level']:<8}{result['risk']['score']:<6}{title}")


def cmd_knowledge(args: argparse.Namespace) -> None:
    analyzer = get_analyzer(require_llm=False)
    if args.query:
        hits = analyzer.kb.search(args.query, top_k=args.limit)
        for hit in hits:
            print(f"[{hit.fact.id}] {hit.fact.title}  score={hit.score:.3f}  type={hit.match_type}")
            print(f"  {hit.fact.fact}")
            if hit.matched_spans:
                print(f"  命中：{'、'.join(hit.matched_spans)}")
            print()
    else:
        for fact in analyzer.kb.facts[: args.limit]:
            print(f"[{fact.id}] {fact.title}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="康谣智鉴 · 健康科普谣言检测与分级处置系统")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze", help="分析单条内容")
    analyze.add_argument("--text", default="", help="待分析文本")
    analyze.add_argument("--file", default="", help="从 UTF-8 文本文件读取")
    analyze.add_argument("--platform", default="其他", help="发布平台，如 抖音、快手、微博")
    analyze.add_argument("--accounts", type=int, default=1, help="关联账号数")
    analyze.add_argument("--views", type=int, default=0, help="播放/浏览量")
    analyze.add_argument("--technique", action="append", help="技术标注，可重复，如 AI换脸")
    analyze.add_argument("--audience", action="append", help="受众标注，可重复，如 老年群体")
    analyze.add_argument("--no-llm", action="store_true", help="降级模式：仅规则+RAG（仅测试/排障）")
    analyze.add_argument(
        "--mode",
        choices=["legacy", "claims", "auto", "off", "always"],
        default=None,
        help="研判模式：legacy/claims/auto；默认读取 HRG_CLAIM_MODE",
    )
    analyze.add_argument("--json", action="store_true", help="输出完整 JSON")
    analyze.set_defaults(func=cmd_analyze)

    batch = sub.add_parser("batch", help="批量分析 JSONL/JSON")
    batch.add_argument("--file", default=str(SAMPLES_PATH), help="输入 JSONL/JSON")
    batch.add_argument("--out", default="outputs/batch_result.json", help="结果 JSON 输出路径")
    batch.add_argument("--no-llm", action="store_true", help="降级模式：仅规则+RAG（仅测试/排障）")
    batch.add_argument(
        "--mode",
        choices=["legacy", "claims", "auto", "off", "always"],
        default=None,
        help="研判模式：legacy/claims/auto；默认读取 HRG_CLAIM_MODE",
    )
    batch.add_argument("--json", action="store_true")
    batch.set_defaults(func=cmd_batch)

    serve = sub.add_parser("serve", help="启动 Web 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=lambda a: run_server(a.host, a.port))

    knowledge = sub.add_parser("knowledge", help="检索可信知识库")
    knowledge.add_argument("--query", default="")
    knowledge.add_argument("--limit", type=int, default=5)
    knowledge.set_defaults(func=cmd_knowledge)
    return parser


def main() -> None:
    _setup_stdout()
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except LLMUnavailableError as exc:
        raise SystemExit(
            f"错误：{exc}\n"
            "请复制 .env.example 为 .env 并填写 HRG_LLM_BASE_URL / HRG_LLM_API_KEY / HRG_LLM_MODEL；"
            "本地模型可使用 Ollama。仅测试可加 --no-llm。"
        )
    except ValueError as exc:
        raise SystemExit(f"错误：{exc}")
    except KeyboardInterrupt:
        print("\n已取消")


if __name__ == "__main__":
    main()
