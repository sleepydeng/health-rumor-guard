# -*- coding: utf-8 -*-
"""校验并安全导入一批新知识卡。

批次文件放在 data/knowledge/batches/，不会被 KnowledgeBase 直接加载。

用法：
    python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80 --dry-run
    python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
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
    validate_fact_file,
)
from health_rumor.retrieval import KnowledgeBase  # noqa: E402
from health_rumor.taxonomy import load_taxonomy  # noqa: E402

DATA = ROOT / "data"
GUARD_PATH = DATA / "knowledge" / "guard_cases.jsonl"


def _parse_range(value: str) -> tuple[int, int]:
    try:
        low, high = value.split("-", 1)
        low_i, high_i = int(low), int(high)
    except (ValueError, AttributeError) as exc:
        raise argparse.ArgumentTypeError("--expect-range 格式应为 31-80") from exc
    if low_i <= 0 or high_i < low_i:
        raise argparse.ArgumentTypeError("--expect-range 范围非法")
    return low_i, high_i


def _format_issues(issues: list[Issue], *, limit: int = 40) -> str:
    lines = [str(item) for item in issues[:limit]]
    if len(issues) > limit:
        lines.append(f"……其余 {len(issues) - limit} 条省略")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="校验并导入一批新知识卡")
    parser.add_argument("--facts", default=str(FACTS_PATH), help="生产知识卡 JSONL")
    parser.add_argument("--batch", required=True, help="批次 JSONL")
    parser.add_argument("--expect-range", type=_parse_range, default=None, help="预期 ID 范围，如 31-80")
    parser.add_argument("--dry-run", action="store_true", help="只校验，不写入")
    parser.add_argument("--allow-nonactive", action="store_true", help="允许导入 draft/retired 卡")
    args = parser.parse_args()

    facts_path = Path(args.facts)
    batch_path = Path(args.batch)
    if not batch_path.is_file():
        raise SystemExit(f"批次文件不存在：{batch_path}")
    if batch_path.resolve() == facts_path.resolve():
        raise SystemExit("批次文件不能是生产知识库本身")

    try:
        batch_rows = read_jsonl(batch_path)
    except ValueError as exc:
        raise SystemExit(f"批次读取失败：{exc}") from exc
    if not batch_rows:
        raise SystemExit("批次为空")

    errors: list[str] = []
    warnings: list[str] = []
    existing_rows = read_jsonl(facts_path)
    existing_ids = {str(row.get("id", "")) for row in existing_rows}
    if args.expect_range:
        low, high = args.expect_range
        for row in batch_rows:
            fid = str(row.get("id", "") or "")
            if not (fid.startswith("F") and fid[1:].isdigit() and low <= int(fid[1:]) <= high):
                errors.append(f"{fid or '?'} 不在预期 ID 范围 F{low:03d}-F{high:03d}")
    for row in batch_rows:
        fid = str(row.get("id", "") or "")
        if fid in existing_ids:
            errors.append(f"{fid} 已存在于生产知识库")
        status = row.get("status", "active")
        if status != "active" and not args.allow_nonactive:
            errors.append(f"{fid} status={status}，未使用 --allow-nonactive")

    # 合并到临时文件，复用完整的 schema/重复校验与 Guard 检查。
    with tempfile.TemporaryDirectory(prefix="hrg-import-") as tmpdir:
        tmpdir_path = Path(tmpdir)
        combined_path = tmpdir_path / "combined.jsonl"
        existing_text = facts_path.read_text(encoding="utf-8").rstrip("\n")
        batch_lines = [
            line for line in batch_path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        combined_path.write_text(
            existing_text + "\n" + "\n".join(batch_lines) + "\n",
            encoding="utf-8",
        )
        catalog = load_health_topics()
        taxonomy = load_taxonomy()
        report = validate_fact_file(
            combined_path,
            catalog=catalog,
            c11_labels=taxonomy.valid_labels("C11"),
            c10_labels=taxonomy.valid_labels("C10"),
        )
        for item in report.issues:
            if item.level == "error":
                errors.append(item.message)
            else:
                warnings.append(item.message)
        if errors:
            print("导入前校验失败：")
            print(_format_issues([Issue("error", item) for item in errors]))
            raise SystemExit(1)

        try:
            kb = KnowledgeBase(combined_path)
        except ValueError as exc:
            raise SystemExit(f"合并知识库加载失败：{exc}") from exc

        if GUARD_PATH.is_file():
            guard_cases = read_jsonl(GUARD_PATH)
            guard_issues = check_guard_corpus(kb, guard_cases)
            for item in guard_issues:
                errors.append(item.message)
        for path in discover_eval_files(DATA / "eval"):
            if path.name in {"phase1_heldout.jsonl", "phase2_heldout.jsonl", "phase2b_heldout.jsonl"}:
                continue
            try:
                cases = read_jsonl(path)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            for item in check_eval_false_positives(kb, cases):
                errors.append(item.message)

        if errors:
            print("导入被拒绝：")
            print(_format_issues([Issue("error", item) for item in errors]))
            raise SystemExit(1)

        print(f"批次：{batch_path}")
        print(f"待导入：{len(batch_rows)} 张；合并后 active：{len(kb)} 张；fingerprint：{kb.fingerprint}")
        if warnings:
            print(f"警告：{len(warnings)} 条（前 5 条）")
            for item in warnings[:5]:
                print(f"  {item}")
        if args.dry_run:
            print("dry-run：未写入。")
            return

        raw = facts_path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            raw += b"\n"
        addition = ("\n".join(batch_lines) + "\n").encode("utf-8")
        fd, temp_name = tempfile.mkstemp(prefix="facts-", suffix=".jsonl", dir=str(facts_path.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw + addition)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, facts_path)
        finally:
            if Path(temp_name).exists():
                Path(temp_name).unlink()
        print(f"已导入并写入：{facts_path}（新增 {len(batch_rows)} 张）")


if __name__ == "__main__":
    main()
