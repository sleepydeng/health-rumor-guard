# -*- coding: utf-8 -*-
"""可解释研判叙述与“辟谣科普卡”生成。"""
from __future__ import annotations

import re

from .classifier import DimensionResult
from .config import DISCLAIMER
from .text import clean_for_display


def _label_text(dimensions: dict[str, DimensionResult], code: str, skip: set[str] | None = None) -> str:
    dim = dimensions.get(code)
    if not dim:
        return ""
    skip = skip or set()
    labels = [x.label for x in dim.labels if x.label not in skip]
    return "、".join(labels[:4])


def build_narrative(
    text: str,
    verdict: dict,
    risk: dict,
    dimensions: dict[str, DimensionResult],
    evidence: list,
    routing: list[dict],
    actions: list[str],
) -> dict:
    label = verdict.get("label", "存疑")
    conf = int(round(float(verdict.get("confidence", 0)) * 100))
    bullets: list[str] = []

    if label == "谣言":
        opening = f"综合判定为【谣言】（置信度 {conf}%）：核心说法与可信健康知识冲突。"
    elif label == "误导":
        opening = f"综合判定为【误导】（置信度 {conf}%）：内容包含部分真实信息，但结论被夸大或偷换。"
    elif label == "存疑":
        opening = f"综合判定为【存疑】（置信度 {conf}%）：现有证据不足以证实或证伪，建议等待权威机构核实。"
    elif label == "可信":
        opening = f"综合判定为【可信】（置信度 {conf}%）：未发现与权威共识冲突的表述。"
    else:
        opening = f"综合判定为【非健康】（置信度 {conf}%）：内容与健康、医疗、养生主题无关。"

    if evidence:
        top = evidence[0]
        fact = top.fact if hasattr(top, "fact") else top
        spans = getattr(top, "matched_spans", []) or []
        if spans:
            bullets.append(f"知识库匹配：《{fact.title}》；命中表述“{'、'.join(spans[:3])}”。")
        else:
            bullets.append(f"知识库匹配：《{fact.title}》。")

    key_dims = []
    for code, skip in (
        ("C2", set()),
        ("C3", set()),
        ("C4", {"无伪装（普通自媒体）"}),
        ("C5", {"无明确牟利"}),
        ("C6", {"无"}),
        ("C7", set()),
        ("C8", set()),
        ("C9", {"普通大众"}),
        ("C10", set()),
    ):
        text_value = _label_text(dimensions, code, skip)
        if text_value:
            name = dimensions[code].name
            key_dims.append(f"{name}：{text_value}")
    if key_dims:
        bullets.append("多维标签：" + "；".join(key_dims) + "。")

    industry = _label_text(dimensions, "C11", {"其他"})
    if industry:
        bullets.append(f"涉事行业：{industry}。")

    factors = [f"{x['label']}（+{x['points']}）" for x in risk.get("factors", []) if x.get("points", 0) > 0]
    if factors:
        bullets.append("风险构成：" + "、".join(factors[:8]) + f"；基础分 {risk.get('base_score')} × 判定系数 {risk.get('verdict_factor')}。")

    effective_adjustments = [x for x in risk.get("adjustments", []) if x.get("effective")]
    for adj in effective_adjustments:
        bullets.append(f"规则调整（{adj['rule']}）：{adj['reason']}，调整至 {adj['value']} 分。")
    triggered = [x for x in risk.get("adjustments", []) if not x.get("effective")]
    if triggered:
        names = "、".join(x["rule"] for x in triggered)
        bullets.append(f"另触发兜底规则 {names}，因基础分已高于阈值，未改变最终分值。")

    bullets.append(
        f"综合风险评分 {risk.get('score')}/100，等级【{risk.get('level')}】；建议响应：{risk.get('response', '')}。"
    )

    if routing:
        names = "、".join(x["short"] for x in routing)
        bullets.append(f"建议归口：{names}。")
    else:
        bullets.append("未触发监管转办条件，可作为科普素材或留档观察。")

    if actions:
        bullets.append("处置建议：" + "；".join(actions[:4]) + "。")

    lead = (
        f"综合风险评分 {risk.get('score')}/100，等级【{risk.get('level')}】；"
        f"建议{risk.get('response', '')}。"
    )
    narrative = opening + " " + lead
    return {"narrative": narrative, "bullets": bullets}


def _advice_for(dimensions: dict[str, DimensionResult]) -> list[str]:
    labels = {
        code: set(dim.label_names)
        for code, dim in dimensions.items()
    }
    advice: list[str] = []
    if "延误诊疗停药恶化" in labels.get("C10", set()):
        advice.append("正在服药的患者请先咨询主治医生，不要因短视频或网文自行停药、换药。")
    if "群众财产损失" in labels.get("C10", set()):
        advice.append("不要通过私信、微信群或陌生链接转账；保健食品认准“蓝帽子”标志和批准文号。")
    if "公共卫生秩序" in labels.get("C10", set()):
        advice.append("疫苗与传染病相关信息以疾控部门和官方发布为准。")
    if "侵害被冒用名人名誉信誉" in labels.get("C10", set()):
        advice.append("发现 AI 换脸、伪造名人代言，请向平台举报并保留原始链接与截图。")
    if "老年群体" in labels.get("C9", set()):
        advice.append("子女可把权威辟谣转给家中老人，提醒“免费体验、专家讲座、限时特价”多为营销套路。")
    if "慢性病患者" in labels.get("C9", set()) or "肿瘤患者" in labels.get("C9", set()):
        advice.append("慢性病和肿瘤治疗需要个体化方案，任何“根治/替代治疗”说法都应先请医生核实。")
    if not advice:
        advice.append("遇到健康类信息，先看来源、再看证据，优先选择政府、医院、学会等权威渠道。")
    advice.append("把这条内容转发给家人前，先查一查原始来源和作者资质。")
    return advice[:5]


def build_science_card(
    text: str,
    verdict: dict,
    risk: dict,
    dimensions: dict[str, DimensionResult],
    evidence: list,
) -> dict:
    label = verdict.get("label", "存疑")
    claim = clean_for_display(text, 72)
    first_sentence = re.split(r"[。！？!?；;\n]", text)[0].strip() or text
    short_claim = clean_for_display(first_sentence, 34)
    top = evidence[0] if evidence else None
    fact = getattr(top, "fact", top) if top else None

    if label == "谣言":
        title = f"别信！「{short_claim}」是谣言"
    elif label == "误导":
        title = f"当心！「{short_claim}」可能误导你"
    elif label == "存疑":
        title = f"「{short_claim}」是真的吗？先别急着信"
    elif label == "可信":
        title = "这条健康信息基本可信，但要注意个体差异"
    else:
        title = "这条内容与健康主题无关"

    secondary = verdict.get("evidence_strength") == "secondary"
    if fact:
        truth = fact.fact
        why = fact.explanation
        sources = fact.sources
    elif label == "谣言":
        if secondary:
            truth = "本地知识库暂无直接证据；模型内部知识提示该说法可能失实，建议权威机构复核。"
            why = "模型内部知识不能替代可核验的官方来源，请以主管部门和权威指南为准。"
        else:
            truth = "该说法与现有权威健康知识冲突，可能误导健康决策。"
            why = "健康结论需要可核验的证据支持，不能仅凭个案或营销话术判断。"
        sources = []
    elif label == "误导":
        truth = "该说法包含夸大、绝对化或片面归因，不能直接作为健康决策依据。"
        why = "健康结论需要证据支持，个案体验和营销话术不能替代临床研究。"
        sources = []
    elif label == "存疑":
        truth = "目前公开证据不足，暂无法确认该说法。"
        why = "涉及健康决策的信息，应由权威机构结合研究证据审慎判断。"
        sources = []
    elif label == "可信":
        truth = "未发现明显失实，但健康建议仍需结合个人病史与医生意见。"
        why = "科普信息不能替代个体化诊疗。"
        sources = []
    else:
        truth = "内容未涉及健康主题。"
        why = ""
        sources = []

    advice = _advice_for(dimensions)
    risk_tags = []
    if fact:
        risk_tags = list(getattr(fact, "risk_tags", []))
    if not risk_tags:
        c10 = dimensions.get("C10")
        if c10:
            risk_tags = [x.label for x in c10.labels if x.label != "普通大众"]

    source_lines = []
    for source in sources:
        title_text = str(source.get("title", "")).strip()
        if not title_text.startswith("《"):
            title_text = f"《{title_text}》"
        source_lines.append(f"{source.get('org', '')}{title_text}{source.get('url', '')}")
    md_lines = [
        f"### {title}",
        "",
        f"**网传说法**：{claim}",
        "",
        f"**事实核查**：{truth}",
    ]
    if why:
        md_lines += ["", f"**为什么**：{why}"]
    if advice:
        md_lines += ["", "**建议**："]
        md_lines += [f"- {item}" for item in advice]
    if source_lines:
        md_lines += ["", "**参考来源**："]
        md_lines += [f"- {item}" for item in source_lines]
    if secondary:
        md_lines += [
            "",
            "> 注意：本结论使用了模型内部知识，未经外部检索核实，不构成权威引用；请以主管部门和权威指南为准。",
        ]
    md_lines += [
        "",
        f"**风险等级**：{risk.get('level')}（{risk.get('score')}/100）",
        "",
        f"> {DISCLAIMER}",
    ]

    return {
        "title": title,
        "claim": claim,
        "truth": truth,
        "why": why,
        "advice": advice,
        "sources": sources,
        "risk_tags": risk_tags,
        "risk_level": risk.get("level"),
        "evidence_type": (
            "local_kb" if fact else "model_knowledge" if secondary else "rules" if label != "非健康" else "none"
        ),
        "source_disclaimer": (
            "模型内部知识，未经外部检索核实，不构成权威引用" if secondary else ""
        ),
        "markdown": "\n".join(md_lines),
    }
