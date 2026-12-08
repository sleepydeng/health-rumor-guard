# -*- coding: utf-8 -*-
"""知识库 schema、健康主题词表与评测数据的一致性校验。

该模块只依赖标准库和本包的 text/config，不依赖检索器，避免循环导入。
"""
from __future__ import annotations

import difflib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from .config import HEALTH_TOPICS_PATH
from .text import (
    char_ngrams,
    is_debunking_sentence,
    is_negated,
    is_question_context,
    normalize_text,
)

FACT_ID_RE = re.compile(r"^F(\d{3})$")
UPDATED_RE = re.compile(r"^\d{4}-\d{2}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ALLOWED_STATUS = {"active", "draft", "retired"}
ALLOWED_SOURCE_TYPES = {
    "guideline",
    "standard",
    "factsheet",
    "official_website",
    "systematic_review",
    "textbook",
}
AUTHORITATIVE_SOURCE_TYPES = {
    "guideline",
    "standard",
    "factsheet",
    "systematic_review",
}
TRUSTED_DOMAIN_SUFFIXES = (
    "gov.cn",
    "who.int",
    "cochranelibrary.com",
    "cdc.gov",
    "nih.gov",
    "nhs.uk",
    "mayoclinic.org",
    "msdmanuals.cn",
    "cnsoc.org",
    "cma.org.cn",
    "chinacdc.cn",
    "nccd.org.cn",
    "diab.net.cn",
    "chinacancer.org",
    "caca.org.cn",
    "cfsa.net.cn",
    "piyao.org.cn",
    "kepuchina.cn",
)
FACT_FIELDS = {
    "id",
    "title",
    "topic",
    "keywords",
    "aliases",
    "health_topics",
    "misinfo_patterns",
    "support_patterns",
    "misinfo_examples",
    "support_examples",
    "fact",
    "explanation",
    "sources",
    "risk_tags",
    "updated",
    "status",
    "card_version",
    "reviewed_at",
    "replaced_by",
}
_NEGATED_CLAIM = re.compile(
    r"(不会|不能|无法|不可|并非|不是|没有|并未|未|不得|不应|不宜|不必|无需).{0,8}"
    r"(导致|引发|造成|致癌|治疗|治愈|预防|根治|替代|杀死|饿死|伤肾|伤肝|伤身|有毒|有害|致病|扩散|转移|传染|畸形|流产|死亡|含|使用|服用|喂养|滋养|加速|促进|停|停药|停用|减量|禁糖)"
)


@dataclass
class Issue:
    level: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.message}"


@dataclass
class HealthTopicCatalog:
    version: str
    updated: str
    topics: list[dict] = field(default_factory=list)

    @property
    def names(self) -> set[str]:
        return {item["topic"] for item in self.topics}

    @property
    def targets(self) -> dict[str, int]:
        return {item["topic"]: int(item["target_phase1"]) for item in self.topics}

    def definition(self, topic: str) -> str:
        for item in self.topics:
            if item["topic"] == topic:
                return str(item.get("definition", ""))
        return ""


@dataclass
class FactFileReport:
    path: Path
    rows: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def active_rows(self) -> list[dict]:
        return [row for row in self.rows if row.get("status", "active") == "active"]

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.issues if item.level == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.issues if item.level == "warning")


def read_jsonl(path: str | Path) -> list[dict]:
    rows: list[dict] = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_no} JSON 错误：{exc}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"{path}:{line_no} 必须是 JSON 对象")
        rows.append(item)
    return rows


def load_health_topics(path: str | Path = HEALTH_TOPICS_PATH) -> HealthTopicCatalog:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} 必须是 JSON 对象")
    topics = data.get("topics")
    if not isinstance(topics, list) or not topics:
        raise ValueError(f"{path} 缺少非空 topics")
    names: list[str] = []
    for index, item in enumerate(topics, 1):
        if not isinstance(item, dict):
            raise ValueError(f"{path} topics[{index}] 必须是对象")
        name = item.get("topic")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{path} topics[{index}] 缺少 topic")
        target = item.get("target_phase1")
        if isinstance(target, bool) or not isinstance(target, int) or target < 0:
            raise ValueError(f"{path} topics[{index}] target_phase1 必须是非负整数")
        names.append(name)
    if len(set(names)) != len(names):
        raise ValueError(f"{path} topic 重复")
    return HealthTopicCatalog(
        version=str(data.get("version", "")),
        updated=str(data.get("updated", "")),
        topics=topics,
    )


def discover_eval_files(eval_dir: str | Path) -> list[Path]:
    return sorted(Path(eval_dir).glob("*.jsonl"))


def _add(issues: list[Issue], level: str, message: str) -> None:
    issues.append(Issue(level, message))


def _valid_month(value: object) -> bool:
    if not isinstance(value, str) or not UPDATED_RE.match(value):
        return False
    year, month = (int(part) for part in value.split("-"))
    return 1 <= month <= 12 and year >= 2000


def _valid_date(value: object) -> bool:
    if not isinstance(value, str) or not DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _future_month(value: str, today: date) -> bool:
    year, month = (int(part) for part in value.split("-"))
    return (year, month) > (today.year, today.month)


def _str_value(raw: dict, key: str, issues: list[Issue], *, required: bool = True) -> str:
    value = raw.get(key)
    if value is None:
        if required:
            _add(issues, "error", f"{raw.get('id', '?')} 缺少字段 {key}")
        return ""
    if not isinstance(value, str):
        _add(issues, "error", f"{raw.get('id', '?')} 字段 {key} 必须是字符串")
        return ""
    if required and not value.strip():
        _add(issues, "error", f"{raw.get('id', '?')} 字段 {key} 不能为空")
    return value.strip()


def _str_list(
    raw: dict,
    key: str,
    issues: list[Issue],
    *,
    required: bool = True,
    min_items: int = 0,
    max_items: int | None = None,
) -> list[str]:
    fid = raw.get("id", "?")
    value = raw.get(key)
    if value is None:
        if required:
            _add(issues, "error", f"{fid} 缺少字段 {key}")
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        _add(issues, "error", f"{fid} 字段 {key} 必须是字符串列表")
        return []
    cleaned = [item.strip() for item in value if item.strip()]
    if len(cleaned) != len(value):
        _add(issues, "error", f"{fid} 字段 {key} 不能包含空白项")
    if len(cleaned) < min_items:
        _add(issues, "error", f"{fid} 字段 {key} 至少需要 {min_items} 项")
    if max_items is not None and len(cleaned) > max_items:
        _add(issues, "error", f"{fid} 字段 {key} 最多 {max_items} 项")
    if len(set(cleaned)) != len(cleaned):
        _add(issues, "error", f"{fid} 字段 {key} 存在重复项")
    return cleaned


def _pattern_list(
    raw: dict,
    key: str,
    issues: list[Issue],
    *,
    is_new: bool,
    min_items: int = 1,
    max_items: int,
) -> list[str]:
    patterns = _str_list(
        raw, key, issues, required=True, min_items=min_items, max_items=max_items
    )
    fid = raw.get("id", "?")
    for pattern in patterns:
        if not 4 <= len(pattern) <= 160:
            _add(issues, "error", f"{fid} {key} 长度应在 4-160：{pattern}")
        if pattern.strip() in {".*", ".+"}:
            _add(issues, "error", f"{fid} {key} 禁止裸通配：{pattern}")
        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            _add(issues, "error", f"{fid} {key} 正则错误：{pattern} ({exc})")
            continue
        if compiled.search("") is not None:
            _add(issues, "error", f"{fid} {key} 不能匹配空字符串：{pattern}")
    return patterns


def _pattern_matches(text: str, patterns: list[str], *, misinfo: bool) -> bool:
    text = normalize_text(text)
    for pattern in patterns:
        try:
            compiled = re.compile(pattern)
        except re.error:
            continue
        for match in compiled.finditer(text):
            start, end = match.span()
            if is_question_context(text, start, end):
                continue
            if misinfo:
                if is_negated(text, start):
                    continue
                if _NEGATED_CLAIM.search(match.group(0)):
                    continue
                if is_debunking_sentence(text, start):
                    continue
            return True
    return False


def _source_issues(raw: dict, issues: list[Issue], *, is_new: bool) -> None:
    fid = raw.get("id", "?")
    sources = raw.get("sources")
    if not isinstance(sources, list) or not sources:
        _add(issues, "error", f"{fid} sources 必须是非空列表")
        return
    has_authoritative = False
    has_accessed = False
    for index, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            _add(issues, "error", f"{fid} sources[{index}] 必须是对象")
            continue
        for key in ("org", "title", "url", "year"):
            value = source.get(key)
            if not isinstance(value, str) or not value.strip():
                _add(issues, "error", f"{fid} sources[{index}].{key} 必须是非空字符串")
        url = str(source.get("url", "") or "")
        if not re.match(r"^https?://", url):
            _add(issues, "error", f"{fid} sources[{index}].url 必须以 http(s):// 开头")
        year = str(source.get("year", "") or "")
        if year and not re.match(r"^\d{4}", year):
            _add(issues, "error", f"{fid} sources[{index}].year 应以四位年份开头")
        source_type = source.get("source_type")
        if source_type is not None:
            if source_type not in ALLOWED_SOURCE_TYPES:
                _add(issues, "error", f"{fid} sources[{index}].source_type 非法：{source_type}")
            elif source_type in AUTHORITATIVE_SOURCE_TYPES:
                has_authoritative = True
        accessed = source.get("accessed")
        if accessed is not None:
            if not _valid_date(accessed):
                _add(issues, "error", f"{fid} sources[{index}].accessed 必须是 YYYY-MM-DD")
            else:
                has_accessed = True
        domain = urlparse(url).hostname or ""
        if domain and not any(domain == suffix or domain.endswith("." + suffix) for suffix in TRUSTED_DOMAIN_SUFFIXES):
            _add(issues, "warning", f"{fid} sources[{index}] 域名不在常用权威机构清单：{domain}")
    if is_new:
        if not has_authoritative:
            _add(issues, "error", f"{fid} 新卡至少需要一个 guideline/standard/factsheet/systematic_review 来源")
        if not has_accessed:
            _add(issues, "error", f"{fid} 新卡来源至少需要一个 accessed 日期")
    else:
        if not has_authoritative:
            _add(issues, "warning", f"{fid} 旧卡来源缺少 source_type（迁移期允许）")
        if not has_accessed:
            _add(issues, "warning", f"{fid} 旧卡来源缺少 accessed（迁移期允许）")


def validate_fact_dict(
    raw: dict,
    *,
    catalog: HealthTopicCatalog,
    c11_labels: set[str],
    c10_labels: set[str],
    legacy: bool = False,
    today: date | None = None,
) -> list[Issue]:
    today = today or date.today()
    issues: list[Issue] = []
    if not isinstance(raw, dict):
        return [Issue("error", "知识卡必须是 JSON 对象")]
    fid = raw.get("id")
    if not isinstance(fid, str) or not FACT_ID_RE.match(fid):
        _add(issues, "error", f"知识卡 id 非法：{fid!r}")
        fid = str(fid or "?")
    match = FACT_ID_RE.match(fid)
    is_new = (not legacy) and (int(match.group(1)) >= 31 if match else True)
    for key in sorted(set(raw) - FACT_FIELDS):
        _add(issues, "warning", f"{fid} 未知字段 {key}（会被加载器忽略）")

    _str_value(raw, "title", issues)
    _str_value(raw, "fact", issues)
    _str_value(raw, "explanation", issues)
    topic = _str_list(raw, "topic", issues, required=True, min_items=1)
    for label in topic:
        if label not in c11_labels:
            _add(issues, "error", f"{fid} topic 不在 C11 词表：{label}")
    keywords = _str_list(raw, "keywords", issues, required=True, min_items=2, max_items=12)
    aliases = _str_list(raw, "aliases", issues, required=False, max_items=12)
    for alias in set(aliases) & set(keywords):
        _add(issues, "error", f"{fid} aliases 与 keywords 重复：{alias}")

    status = str(raw.get("status", "active") or "active")
    if status not in ALLOWED_STATUS:
        _add(issues, "error", f"{fid} status 非法：{status}")
    health_topics = _str_list(
        raw,
        "health_topics",
        issues,
        required=status == "active",
        min_items=1 if status == "active" else 0,
        max_items=2,
    )
    for name in health_topics:
        if name not in catalog.names:
            _add(issues, "error", f"{fid} health_topics 不在词表：{name}")
    if status == "active" and not health_topics:
        _add(issues, "error", f"{fid} active 卡必须至少有一个 health_topics")

    misinfo_patterns = _pattern_list(
        raw,
        "misinfo_patterns",
        issues,
        is_new=is_new,
        min_items=1,
        max_items=8 if is_new else 12,
    )
    support_patterns = _pattern_list(
        raw,
        "support_patterns",
        issues,
        is_new=is_new,
        min_items=1,
        max_items=6 if is_new else 12,
    )
    risk_tags = _str_list(raw, "risk_tags", issues, required=False)
    for label in risk_tags:
        if label not in c10_labels:
            _add(issues, "error", f"{fid} risk_tags 不在 C10 词表：{label}")

    updated = _str_value(raw, "updated", issues)
    if updated:
        if not _valid_month(updated):
            _add(issues, "error", f"{fid} updated 必须是 YYYY-MM：{updated}")
        elif _future_month(updated, today):
            _add(issues, "error", f"{fid} updated 不能晚于当前月份：{updated}")
    reviewed_at = _str_value(raw, "reviewed_at", issues, required=status == "active")
    if reviewed_at:
        if not _valid_date(reviewed_at):
            _add(issues, "error", f"{fid} reviewed_at 必须是 YYYY-MM-DD：{reviewed_at}")
        elif date.fromisoformat(reviewed_at) > today:
            _add(issues, "error", f"{fid} reviewed_at 不能是未来日期：{reviewed_at}")
    card_version = raw.get("card_version", 1)
    if isinstance(card_version, bool) or not isinstance(card_version, int) or card_version < 1:
        _add(issues, "error", f"{fid} card_version 必须是正整数")
    replaced_by = raw.get("replaced_by")
    if replaced_by is not None and (not isinstance(replaced_by, str) or not replaced_by.strip()):
        _add(issues, "error", f"{fid} replaced_by 必须是非空字符串或 null")
    if status == "retired" and not replaced_by:
        _add(issues, "error", f"{fid} retired 卡必须填写 replaced_by")
    if status == "active" and replaced_by:
        _add(issues, "warning", f"{fid} active 卡设置了 replaced_by")

    _source_issues(raw, issues, is_new=is_new)

    misinfo_examples = _str_list(
        raw, "misinfo_examples", issues, required=is_new, min_items=1 if is_new else 0, max_items=3
    )
    support_examples = _str_list(
        raw, "support_examples", issues, required=is_new, min_items=1 if is_new else 0, max_items=3
    )
    if is_new:
        for example in misinfo_examples:
            if not _pattern_matches(example, misinfo_patterns, misinfo=True):
                _add(issues, "error", f"{fid} misinfo_examples 未触发本卡谣言模式：{example}")
        for example in support_examples:
            if not _pattern_matches(example, support_patterns, misinfo=False):
                _add(issues, "error", f"{fid} support_examples 未触发本卡支持模式：{example}")
    return issues


def validate_fact_file(
    path: str | Path,
    *,
    catalog: HealthTopicCatalog,
    c11_labels: set[str],
    c10_labels: set[str],
    legacy: bool = False,
    today: date | None = None,
) -> FactFileReport:
    path = Path(path)
    report = FactFileReport(path=path)
    try:
        report.rows = read_jsonl(path)
    except ValueError as exc:
        report.issues.append(Issue("error", str(exc)))
        return report

    seen_ids: dict[str, int] = {}
    titles: list[tuple[str, str]] = []
    facts: list[tuple[str, str]] = []
    patterns: dict[str, str] = {}
    source_urls: dict[str, str] = {}
    for line_no, raw in enumerate(report.rows, 1):
        report.issues.extend(
            validate_fact_dict(
                raw,
                catalog=catalog,
                c11_labels=c11_labels,
                c10_labels=c10_labels,
                legacy=legacy,
                today=today,
            )
        )
        fid = str(raw.get("id", "") or "")
        if fid:
            if fid in seen_ids:
                _add(report.issues, "error", f"{fid} id 重复（第 {seen_ids[fid]} 行与第 {line_no} 行）")
            else:
                seen_ids[fid] = line_no
            title = re.sub(r"\s+", "", normalize_text(str(raw.get("title", ""))).lower())
            fact = re.sub(r"\s+", "", normalize_text(str(raw.get("fact", ""))).lower())
            if title:
                titles.append((fid, title))
            if fact:
                facts.append((fid, fact))
        for pattern in raw.get("misinfo_patterns", []) + raw.get("support_patterns", []):
            if not isinstance(pattern, str):
                continue
            key = pattern.strip()
            if key in patterns and patterns[key] != fid:
                _add(report.issues, "error", f"{fid} 与 {patterns[key]} 使用了完全相同的模式：{key}")
            else:
                patterns[key] = fid
        for source in raw.get("sources", []) if isinstance(raw.get("sources"), list) else []:
            if not isinstance(source, dict):
                continue
            url = str(source.get("url", "") or "")
            if url:
                if url in source_urls and source_urls[url] != fid:
                    _add(report.issues, "warning", f"{fid} 与 {source_urls[url]} 使用相同来源 URL：{url}")
                else:
                    source_urls[url] = fid

    def _near_duplicates(items: list[tuple[str, str]], label: str) -> None:
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                id_a, text_a = items[i]
                id_b, text_b = items[j]
                if text_a == text_b:
                    _add(report.issues, "error", f"{id_a} 与 {id_b} 的{label}完全重复")
                    continue
                ratio = difflib.SequenceMatcher(None, text_a, text_b).ratio()
                grams_a, grams_b = char_ngrams(text_a), char_ngrams(text_b)
                jaccard = len(grams_a & grams_b) / len(grams_a | grams_b) if grams_a | grams_b else 0.0
                if ratio >= 0.90 or jaccard >= 0.78:
                    _add(
                        report.issues,
                        "warning",
                        f"{id_a} 与 {id_b} 的{label}高度相似（ratio={ratio:.2f}, jaccard={jaccard:.2f}），请人工确认是否重复",
                    )

    _near_duplicates(titles, "标题")
    _near_duplicates(facts, "事实结论")
    return report


def validate_eval_file(
    path: str | Path,
    *,
    facts_by_id: dict[str, dict],
    taxonomy,
) -> list[Issue]:
    issues: list[Issue] = []
    try:
        rows = read_jsonl(path)
    except ValueError as exc:
        return [Issue("error", str(exc))]
    seen_ids: set[str] = set()
    valid_codes = {dim.code for dim in taxonomy.dimensions if dim.code != "C12"}
    for line_no, item in enumerate(rows, 1):
        case_id = item.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            _add(issues, "error", f"{path}:{line_no} 缺少 id")
            continue
        if case_id in seen_ids:
            _add(issues, "error", f"{path}:{line_no} 评测 id 重复：{case_id}")
        seen_ids.add(case_id)
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            _add(issues, "error", f"{case_id} 缺少 text")
        meta = item.get("meta", {})
        if meta is not None and not isinstance(meta, dict):
            _add(issues, "error", f"{case_id} meta 必须是对象")
        gold = item.get("gold")
        if not isinstance(gold, dict):
            _add(issues, "error", f"{case_id} 缺少 gold")
            continue
        if gold.get("verdict") not in taxonomy.verdict_names:
            _add(issues, "error", f"{case_id} verdict 非法：{gold.get('verdict')}")
        if gold.get("risk_level") not in {x["label"] for x in taxonomy.risk_levels}:
            _add(issues, "error", f"{case_id} risk_level 非法：{gold.get('risk_level')}")
        dimensions = gold.get("dimensions", {})
        if not isinstance(dimensions, dict):
            _add(issues, "error", f"{case_id} dimensions 必须是对象")
            dimensions = {}
        for code, labels in dimensions.items():
            if code not in valid_codes:
                _add(issues, "error", f"{case_id} 维度非法：{code}")
                continue
            if not isinstance(labels, list) or any(not isinstance(x, str) for x in labels):
                _add(issues, "error", f"{case_id} {code} 标签必须是字符串列表")
                continue
            valid = taxonomy.valid_labels(code)
            for label in labels:
                if label not in valid:
                    _add(issues, "error", f"{case_id} {code} 标签非法：{label}")
        fact_id = gold.get("evidence_fact")
        if fact_id:
            if fact_id not in facts_by_id:
                _add(issues, "error", f"{case_id} evidence_fact 不存在或不是 active：{fact_id}")
        claims = gold.get("claims")
        if claims is not None:
            if not isinstance(claims, list) or not 1 <= len(claims) <= 3:
                _add(issues, "error", f"{case_id} gold.claims 必须是 1-3 项的列表")
            else:
                for index, claim in enumerate(claims, 1):
                    if not isinstance(claim, dict):
                        _add(issues, "error", f"{case_id} gold.claims[{index}] 必须是对象")
                        continue
                    text_contains = claim.get("text_contains")
                    if not isinstance(text_contains, str) or not text_contains.strip():
                        _add(issues, "error", f"{case_id} gold.claims[{index}] 缺少 text_contains")
                    elif text_contains not in str(item.get("text", "")):
                        _add(issues, "error", f"{case_id} gold.claims[{index}].text_contains 不是原文子串")
                    if claim.get("verdict") not in taxonomy.verdict_names:
                        _add(issues, "error", f"{case_id} gold.claims[{index}].verdict 非法：{claim.get('verdict')}")
        tags = item.get("tags")
        if tags is not None and (not isinstance(tags, list) or any(not isinstance(x, str) for x in tags)):
            _add(issues, "error", f"{case_id} tags 必须是字符串列表")
    return issues


def check_guard_corpus(kb, cases: list[dict], *, top_k: int = 10) -> list[Issue]:
    issues: list[Issue] = []
    for index, case in enumerate(cases, 1):
        text = case.get("text")
        expect = case.get("expect", "no_misinfo")
        if not isinstance(text, str) or not text.strip():
            _add(issues, "error", f"guard_cases 第 {index} 条缺少 text")
            continue
        if expect != "no_misinfo":
            _add(issues, "error", f"guard_cases 第 {index} 条 expect 非法：{expect}")
            continue
        hits = kb.search(text, top_k=top_k)
        matched = [hit for hit in hits if hit.matched_spans]
        if matched:
            detail = "; ".join(f"{hit.fact.id}:{hit.matched_spans}" for hit in matched)
            _add(issues, "error", f"guard 样例误命中谣言模式：{text[:40]} → {detail}")
    return issues


def check_eval_false_positives(kb, cases: list[dict], *, top_k: int = 10) -> list[Issue]:
    issues: list[Issue] = []
    for case in cases:
        gold = case.get("gold", {}) if isinstance(case, dict) else {}
        if gold.get("verdict") not in {"可信", "非健康"}:
            continue
        text = str(case.get("text", "") or "")
        hits = kb.search(text, top_k=top_k)
        matched = [hit for hit in hits if hit.matched_spans]
        if matched:
            detail = "; ".join(f"{hit.fact.id}:{hit.matched_spans}" for hit in matched)
            _add(issues, "error", f"{case.get('id')} 金标准为{gold.get('verdict')}但命中谣言模式：{detail}")
    return issues
