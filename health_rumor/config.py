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
HEALTH_TOPICS_PATH = DATA_DIR / "knowledge" / "health_topics.json"
SAMPLES_PATH = DATA_DIR / "samples" / "cases.jsonl"
EVAL_PATH = DATA_DIR / "eval" / "eval_set.jsonl"

MAX_INPUT_CHARS = int(os.environ.get("HRG_MAX_INPUT_CHARS", "4000"))
MAX_BATCH_ITEMS = int(os.environ.get("HRG_MAX_BATCH_ITEMS", "50"))
TOP_K_EVIDENCE = int(os.environ.get("HRG_TOP_K", "5"))

DISCLAIMER = "本系统输出为 AI 辅助研判结果，仅供科普与监管线索初筛参考，不替代医生诊断、监管部门认定或司法裁判。"


def _env_int(name: str, default: int, low: int | None = None, high: int | None = None) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def _env_float(name: str, default: float, low: float | None = None, high: float | None = None) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class LLMSettings:
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout: int = 45
    temperature: float = 0.1
    json_mode: bool = False
    retries: int = 0

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)

    @classmethod
    def from_env(cls) -> "LLMSettings":
        return cls(
            base_url=os.environ.get("HRG_LLM_BASE_URL", "").rstrip("/"),
            api_key=os.environ.get("HRG_LLM_API_KEY", ""),
            model=os.environ.get("HRG_LLM_MODEL", ""),
            timeout=_env_int("HRG_LLM_TIMEOUT", 45, 1),
            temperature=_env_float("HRG_LLM_TEMPERATURE", 0.1, 0.0, 2.0),
            json_mode=_env_bool("HRG_LLM_JSON_MODE", False),
            retries=_env_int("HRG_LLM_RETRIES", 0, 0, 1),
        )


@dataclass(frozen=True)
class ClaimSettings:
    mode: str = "off"
    max_claims: int = 5
    max_queries: int = 3
    top_k: int = 3
    evidence_max: int = 6
    max_llm_calls: int = 2
    min_valid_ratio: float = 0.5
    temperature: float = 0.0
    model: str = ""
    extract_max_tokens: int = 900
    verify_max_tokens: int = 2000
    auto_min_chars: int = 12
    batch_max_items: int = 20
    model_only_rumor_conf: float = 0.8
    kb_semantic_min_score: float = 0.25
    merge_dimensions: bool = False
    providers: tuple[str, ...] = ("local_kb", "model_knowledge")

    @classmethod
    def from_env(cls) -> "ClaimSettings":
        mode = os.environ.get("HRG_CLAIM_MODE", "off").strip().lower()
        if mode not in {"off", "auto", "always"}:
            mode = "off"
        providers = tuple(
            item.strip()
            for item in os.environ.get("HRG_EVIDENCE_PROVIDERS", "local_kb,model_knowledge").split(",")
            if item.strip()
        ) or ("local_kb",)
        return cls(
            mode=mode,
            max_claims=_env_int("HRG_CLAIM_MAX", 5, 1, 8),
            max_queries=_env_int("HRG_CLAIM_MAX_QUERIES", 3, 1, 5),
            top_k=_env_int("HRG_CLAIM_TOP_K", 3, 1, 10),
            evidence_max=_env_int("HRG_CLAIM_EVIDENCE_MAX", 6, 1, 12),
            max_llm_calls=_env_int("HRG_CLAIM_MAX_LLM_CALLS", 2, 1, 3),
            min_valid_ratio=_env_float("HRG_CLAIM_MIN_VALID_RATIO", 0.5, 0.0, 1.0),
            temperature=_env_float("HRG_CLAIM_TEMPERATURE", 0.0, 0.0, 1.0),
            model=os.environ.get("HRG_CLAIM_MODEL", "").strip(),
            extract_max_tokens=_env_int("HRG_CLAIM_EXTRACT_MAX_TOKENS", 900, 200, 4000),
            verify_max_tokens=_env_int("HRG_CLAIM_VERIFY_MAX_TOKENS", 2000, 400, 8000),
            auto_min_chars=_env_int("HRG_CLAIM_AUTO_MIN_CHARS", 12, 1, 4000),
            batch_max_items=_env_int("HRG_CLAIM_BATCH_MAX_ITEMS", 20, 1, 100),
            model_only_rumor_conf=_env_float("HRG_MODEL_ONLY_RUMOR_CONF", 0.8, 0.0, 1.0),
            kb_semantic_min_score=_env_float("HRG_KB_SEMANTIC_MIN_SCORE", 0.25, 0.0, 1.0),
            merge_dimensions=_env_bool("HRG_CLAIM_MERGE_DIMENSIONS", False),
            providers=providers,
        )


def claim_settings() -> ClaimSettings:
    return ClaimSettings.from_env()


def degraded_allowed() -> bool:
    """仅测试/无模型演示使用；正式运行默认关闭。"""
    return os.environ.get("HRG_ALLOW_DEGRADED", "0").strip() == "1"
