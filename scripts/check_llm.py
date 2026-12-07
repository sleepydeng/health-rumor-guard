# -*- coding: utf-8 -*-
"""验证大模型端点是否可用（尤其适合本地 Ollama）。

用法：
    python scripts/check_llm.py

读取 .env / 环境变量中的 HRG_LLM_BASE_URL、HRG_LLM_MODEL、HRG_LLM_API_KEY，
发送一条健康谣言样例，检查：
1. 配置是否完整；
2. 端点能否连通；
3. 返回是否符合 JSON 结构；
4. 单次耗时。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from health_rumor.config import LLMSettings  # noqa: E402
from health_rumor.llm import LLMAdvisor  # noqa: E402
from health_rumor.taxonomy import load_taxonomy  # noqa: E402


def main() -> None:
    settings = LLMSettings.from_env()
    print("配置检查")
    print(f"  Base URL : {settings.base_url or '(未设置)'}")
    print(f"  Model    : {settings.model or '(未设置)'}")
    print(f"  API Key  : {'已设置' if settings.api_key else '(空，本地模型可留空)'}")
    print(f"  Timeout  : {settings.timeout}s")

    if not settings.enabled:
        print("\n[失败] 尚未配置大模型。")
        print("请设置 HRG_LLM_BASE_URL 和 HRG_LLM_MODEL，例如：")
        print('  HRG_LLM_BASE_URL="http://127.0.0.1:11434/v1"')
        print('  HRG_LLM_MODEL="qwen2.5:7b"')
        print("或写入项目根目录的 .env。")
        raise SystemExit(1)

    print("\n正在调用模型（本地 CPU 可能需要 30–120 秒）……")
    advisor = LLMAdvisor(settings)
    started = time.perf_counter()
    result = advisor.analyze(
        "高血压不用吃药，每天拍打就能根治。",
        {"platform": "微信群"},
        [],
        load_taxonomy(),
    )
    elapsed = time.perf_counter() - started

    if result.get("status") != "ok":
        print(f"\n[失败] {result.get('status')}：{result.get('message', '')}")
        print("\n常见排查：")
        print("1. Ollama 是否启动：ollama list / ollama serve")
        print("2. 模型是否已拉取：ollama pull qwen2.5:7b")
        print("3. Base URL 是否为 http://127.0.0.1:11434/v1")
        print("4. 首次加载较慢，可把 HRG_LLM_TIMEOUT 调到 180")
        raise SystemExit(1)

    print("\n[成功] 模型已连通")
    print(f"  耗时      : {elapsed:.2f}s")
    print(f"  判定建议  : {result.get('verdict')}（置信度 {result.get('verdict_confidence')}）")
    print(f"  标签建议  : {result.get('dimensions')}")
    print(f"  复核意见  : {result.get('comment', '')[:200]}")


if __name__ == "__main__":
    main()
