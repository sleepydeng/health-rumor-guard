# -*- coding: utf-8 -*-
"""项目路径、.env 加载与运行配置。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
STATIC_DIR = PROJECT_ROOT / "static"
OUTPUT_DIR = PROJECT_ROOT / "outputs"


def _load_dotenv(path: Path = PROJECT_ROOT / ".env") -> None:
    """极简 .env 加载器：不覆盖已有环境变量，不引入第三方依赖。"""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_dotenv()

TAXONOMY_PATH = DATA_DIR / "taxonomy.json"
FACTS_PATH = DATA_DIR / "knowledge" / "facts.jsonl"
SAMPLES_PATH = DATA_DIR / "samples" / "cases.jsonl"
EVAL_PATH = DATA_DIR / "eval" / "eval_set.jsonl"

MAX_INPUT_CHARS = int(os.environ.get("HRG_MAX_INPUT_CHARS", "4000"))
MAX_BATCH_ITEMS = int(os.environ.get("HRG_MAX_BATCH_ITEMS", "50"))
TOP_K_EVIDENCE = int(os.environ.get("HRG_TOP_K", "5"))

DISCLAIMER = "本系统输出为 AI 辅助研判结果，仅供科普与监管线索初筛参考，不替代医生诊断、监管部门认定或司法裁判。"


@dataclass
class LLMSettings:
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout: int = 45
    temperature: float = 0.1

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)

    @classmethod
    def from_env(cls) -> "LLMSettings":
        return cls(
            base_url=os.environ.get("HRG_LLM_BASE_URL", "").rstrip("/"),
            api_key=os.environ.get("HRG_LLM_API_KEY", ""),
            model=os.environ.get("HRG_LLM_MODEL", ""),
            timeout=int(os.environ.get("HRG_LLM_TIMEOUT", "45")),
            temperature=float(os.environ.get("HRG_LLM_TEMPERATURE", "0.1")),
        )


def degraded_allowed() -> bool:
    """仅测试/无模型演示使用；正式运行默认关闭。"""
    return os.environ.get("HRG_ALLOW_DEGRADED", "0").strip() == "1"
