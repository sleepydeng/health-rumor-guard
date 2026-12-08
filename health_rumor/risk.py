# -*- coding: utf-8 -*-
"""C13 风险分级、放大因子、硬规则扶梯与 C12 部门归口。"""
from __future__ import annotations

from .classifier import DimensionResult
from .taxonomy import Taxonomy

AGENCY_META = {
    "市场监管": {
        "full": "市场监督管理部门",
        "actions": ["核查虚假广告与保健食品功效宣称", "受理 12315 投诉举报", "责令停止发布并依法处罚"],
    },
    "药监": {
        "full": "药品监督管理部门",
        "actions": ["核查药品/医疗器械资质与批准文号", "核查违法宣称与产品质量", "依法处置并公开曝光"],
    },
    "网信": {
        "full": "网信部门 / 网络平台",
        "actions": ["启动平台辟谣与限流", "处置矩阵账号与 AI 伪造内容", "要求深度合成内容显著标识"],
    },
    "卫健": {
        "full": "卫生健康部门",
        "actions": ["组织专家复核健康信息", "开展权威科普纠错", "核查非法行医与违规诊疗线索"],
    },
    "公安": {
        "full": "公安机关",
        "actions": ["核查诈骗、非法集资等犯罪线索", "冻结涉案资金与账号", "依法立案侦查"],
    },
}

AGENCY_ORDER = ["公安", "网信", "市场监管", "药监", "卫健"]


def _labels(dimensions: dict[str, DimensionResult], code: str) -> set[str]:
    dim = dimensions.get(code)
    return set(dim.label_names) if dim else set()


def _has(dimensions: dict[str, DimensionResult], code: str, *names: str) -> bool:
    return bool(_labels(dimensions, code) & set(names))


def _spread_points(meta: dict, taxonomy: Taxonomy) -> tuple[int, list[str]]:
    cfg = taxonomy.risk.get("spread", {})
    points = 0
    reasons: list[str] = []
    platform = str(meta.get("platform", "") or "")
    accounts = int(meta.get("account_count", 1) or 1)
    views = int(meta.get("views", 0) or 0)

    if platform in {"抖音", "快手", "视频号", "小红书", "B站"}:
        points += int(cfg.get("platform_short_video", 1))
        reasons.append(f"公域短视频平台（{platform}）")
    if accounts >= 10:
        points += int(cfg.get("accounts_10", 3))
        reasons.append(f"关联账号 {accounts} 个")
    elif accounts >= 3:
        points += int(cfg.get("accounts_3", 2))
        reasons.append(f"关联账号 {accounts} 个")
    if views >= 1_000_000:
        points += int(cfg.get("views_1m", 2))
        reasons.append(f"播放/浏览约 {views:,}")
    elif views >= 100_000:
        points += int(cfg.get("views_100k", 1))
        reasons.append(f"播放/浏览约 {views:,}")
    cap = int(cfg.get("max", 8))
    if points > cap:
        points = cap
        reasons.append(f"传播放大按上限 {cap} 分计")
    return points, reasons


def score_risk(
    dimensions: dict[str, DimensionResult],
    verdict: dict,
    meta: dict,
    taxonomy: Taxonomy,
) -> dict:
    verdict_label = verdict.get("label", "存疑")
    factor = float(taxonomy.risk.get("verdict_factor", {}).get(verdict_label, 0.65))
    c3 = _labels(dimensions, "C3")
    c5 = _labels(dimensions, "C5")
    c8 = _labels(dimensions, "C8")
    marketing = bool((c3 - {"无"}) or (c5 - {"无明确牟利"}))

    factors: list[dict] = []
    dimension_scores: list[dict] = []
    raw_total = 0

    for dim in taxonomy.dimensions:
        if dim.code in {"C11", "C12"} or dim.max_points <= 0:
            continue
        raw = 0
        dim_factors = []
        for label in dimensions.get(dim.code, DimensionResult(dim.code, dim.name)).labels:
            pts = taxonomy.label_points(dim.code, label.label)
            if pts <= 0:
                continue
            # 名誉侵害只有在存在冒用/名人背书时才计入风险
            if dim.code == "C10" and label.label == "侵害被冒用名人名誉信誉":
                if not (_has(dimensions, "C4", "冒用名人", "伪造机构") or _has(dimensions, "C8", "名人权威肖像语录访谈背书")):
                    dim_factors.append(
                        {"code": dim.code, "name": dim.name, "label": label.label, "points": 0, "counted": False,
                         "note": "未识别到冒用/名人背书，不计分"}
                    )
                    continue
            raw += pts
            dim_factors.append(
                {"code": dim.code, "name": dim.name, "label": label.label, "points": pts, "counted": True}
            )
        capped = min(raw, dim.max_points)
        raw_total += capped
        factors.extend(dim_factors)
        if raw or dim.code in {"C2", "C9", "C10"}:
            dimension_scores.append(
                {
                    "code": dim.code,
                    "name": dim.name,
                    "raw": raw,
                    "points": capped,
                    "max": dim.max_points,
                    "capped": raw > dim.max_points,
                }
            )

    spread, spread_reasons = _spread_points(meta, taxonomy)
    if spread:
        factors.append(
            {"code": "META", "name": "传播放大", "label": "传播规模/渠道", "points": spread,
             "counted": True, "note": "；".join(spread_reasons)}
        )
    dimension_scores.append(
        {"code": "META", "name": "传播放大", "raw": spread, "points": spread, "max": 8, "capped": False}
    )

    base = raw_total + spread
    score = base * factor
    adjustments: list[dict] = []

    serious = verdict_label in {"谣言", "误导"}
    harm = _has(dimensions, "C10", "延误诊疗停药恶化")
    vulnerable = _has(dimensions, "C9", "慢性病患者", "肿瘤患者")
    induce = _has(dimensions, "C3", "诱导停药换药", "诱导购买商品") or _has(dimensions, "C2", "误导就医用药")
    matrix = _has(dimensions, "C7", "矩阵账号批量分发")

    if serious and harm and vulnerable and induce:
        score = max(score, 75)
        adjustments.append(
            {"type": "floor", "value": 75, "rule": "R1",
             "reason": "内容直接诱导慢性病/肿瘤患者停药或换药，可能延误规范诊疗"}
        )
    if (
        serious
        and _has(dimensions, "C6", "AI换脸", "AIGC短视频/数字人")
        and _has(dimensions, "C8", "名人权威肖像语录访谈背书")
        and (marketing or _has(dimensions, "C5", "商品带货"))
    ):
        score = max(score, 75)
        adjustments.append(
            {"type": "floor", "value": 75, "rule": "R2",
             "reason": "AI 伪造权威人士背书并用于商业转化，欺骗性和危害性显著"}
        )
    if serious and matrix and _has(dimensions, "C9", "老年群体", "慢性病患者", "肿瘤患者"):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R3",
             "reason": "矩阵账号面向易感人群批量分发，存在规模化传播风险"}
        )
    if serious and _has(dimensions, "C5", "商品带货") and _has(dimensions, "C10", "群众财产损失") and _has(dimensions, "C9", "老年群体"):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R4",
             "reason": "针对老年人的带货内容存在明确财产损失风险"}
        )
    if serious and _has(dimensions, "C10", "公共卫生秩序") and _has(dimensions, "C9", "孕产妇婴幼儿家长"):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R5",
             "reason": "涉及母婴与公共卫生，错误信息可能影响群体性健康决策"}
        )
    if (
        serious
        and _has(dimensions, "C6", "AI换脸", "AIGC短视频/数字人")
        and _has(dimensions, "C2", "夸大功效", "误导就医用药")
        and _has(dimensions, "C3", "诱导购买商品")
    ):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R6",
             "reason": "AI 生成技术叠加功效夸大与带货，具备较强欺骗性"}
        )
    if (
        serious
        and _has(dimensions, "C4", "冒用名人", "伪造机构")
        and _has(dimensions, "C3", "诱导购买商品")
        and _has(dimensions, "C10", "群众财产损失")
    ):
        score = max(score, 75)
        adjustments.append(
            {"type": "floor", "value": 75, "rule": "R8",
             "reason": "冒用名人或伪造机构身份直接带货，欺骗性强，易造成较大财产损失"}
        )
    if (
        serious
        and _labels(dimensions, "C2")
        and (_labels(dimensions, "C7") or _labels(dimensions, "C8"))
    ):
        score = max(score, 25)
        adjustments.append(
            {"type": "floor", "value": 25, "rule": "R9",
             "reason": "已确认存在健康失实或夸大，并在公开/半公开渠道传播，至少按一般风险处置"}
        )
    if (
        serious
        and _has(dimensions, "C5", "商品带货")
        and _has(dimensions, "C10", "群众财产损失")
        and (_has(dimensions, "C3", "诱导购买商品") or matrix)
    ):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R10",
             "reason": "已确认谣言叠加带货与财产损失风险，至少按较大风险处置"}
        )
    if (
        verdict_label == "存疑"
        and _labels(dimensions, "C2")
        and _has(dimensions, "C9", "慢性病患者", "肿瘤患者")
    ):
        score = max(score, 25)
        adjustments.append(
            {"type": "floor", "value": 25, "rule": "R11",
             "reason": "虽未核实，但内容涉及慢病/肿瘤人群且存在可疑健康断言，先按一般风险监测"}
        )
    views = int(meta.get("views", 0) or 0)
    if (
        serious
        and _has(dimensions, "C10", "公众恐慌")
        and _has(dimensions, "C9", "孕产妇婴幼儿家长", "老年群体", "慢性病患者", "肿瘤患者")
        and views >= 1_000_000
    ):
        score = max(score, 50)
        adjustments.append(
            {"type": "floor", "value": 50, "rule": "R12",
             "reason": "食品安全/公众恐慌类谣言叠加易感人群与百万级传播，至少按较大风险处置"}
        )
    if serious and _has(dimensions, "C10", "公众恐慌") and views >= 100_000:
        score = max(score, 25)
        adjustments.append(
            {"type": "floor", "value": 25, "rule": "R7",
             "reason": "谣言已形成一定传播规模并引发公众恐慌，至少按一般风险处置"}
        )

    caps = taxonomy.risk.get("caps", {})
    # 标记兜底规则是否真的改变了分数；基础分已更高时仅记录“已满足”
    floor_adjs = [a for a in adjustments if a["type"] == "floor"]
    if floor_adjs:
        max_floor = max(a["value"] for a in floor_adjs)
        for adj in floor_adjs:
            adj["effective"] = bool(base < max_floor and adj["value"] == max_floor)

    pre_cap = score
    if verdict_label == "可信":
        cap = int(caps.get("可信有营销", 49)) if marketing else int(caps.get("可信无营销", 24))
        if score > cap:
            adjustments.append(
                {"type": "cap", "value": cap, "rule": "CAP-可信", "effective": True,
                 "reason": "结论基本可信，即使存在营销也仅按一般风险上限处理"}
            )
        score = min(score, cap)
    elif verdict_label == "非健康":
        cap = int(caps.get("非健康", 10))
        if score > cap:
            adjustments.append(
                {"type": "cap", "value": cap, "rule": "CAP-非健康", "effective": True,
                 "reason": "内容与健康主题无关"}
            )
        score = min(score, cap)
    elif verdict_label == "存疑":
        cap = int(caps.get("存疑", 69))
        if score > cap:
            adjustments.append(
                {"type": "cap", "value": cap, "rule": "CAP-存疑", "effective": True,
                 "reason": "证据不足，未核实前不直接定为重大"}
            )
        score = min(score, cap)

    if verdict.get("evidence_strength") == "secondary":
        cap = int(caps.get("model_knowledge_only", 69))
        if score > cap:
            adjustments.append(
                {"type": "cap", "value": cap, "rule": "CAP-模型知识", "effective": True,
                 "reason": "结论仅依据模型内部知识，未获本地权威证据支持，风险上限"}
            )
        score = min(score, cap)

    for adj in adjustments:
        if adj["type"] == "cap":
            adj.setdefault("effective", False)
    score = int(round(max(0, min(100, score))))
    level = taxonomy.risk_level(score)

    label_count = sum(
        len([x for x in dimensions.get(code, DimensionResult(code, code)).labels if taxonomy.label_points(code, x.label) > 0])
        for code in ["C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10"]
    )
    if float(verdict.get("confidence", 0)) >= 0.75 and label_count >= 4:
        confidence = "高"
    elif float(verdict.get("confidence", 0)) >= 0.5 and label_count >= 2:
        confidence = "中"
    else:
        confidence = "低"
    if verdict.get("evidence_strength") == "secondary":
        confidence = "低"

    factors.sort(key=lambda x: (-x["points"], x["code"]))
    return {
        "score": score,
        "level": level["label"],
        "color": level.get("color", "#667085"),
        "description": level.get("description", ""),
        "response": level.get("response", ""),
        "confidence": confidence,
        "verdict_factor": factor,
        "base_score": round(base, 1),
        "dimension_scores": dimension_scores,
        "factors": factors,
        "spread": {"points": spread, "reasons": spread_reasons},
        "adjustments": adjustments,
    }


def route_agencies(
    dimensions: dict[str, DimensionResult],
    verdict: dict,
    risk: dict,
    taxonomy: Taxonomy,
) -> tuple[list[dict], list[str]]:
    verdict_label = verdict.get("label", "存疑")
    if verdict_label in {"可信", "非健康"}:
        return [], ["无需转办；可作为常规科普素材使用。"]

    reasons: dict[str, list[str]] = {}
    c11 = _labels(dimensions, "C11")
    c3 = _labels(dimensions, "C3")
    c8 = _labels(dimensions, "C8")
    c10 = _labels(dimensions, "C10")
    serious = verdict_label in {"谣言", "误导"}

    def add(agency: str, reason: str) -> None:
        reasons.setdefault(agency, [])
        if reason not in reasons[agency]:
            reasons[agency].append(reason)

    if c11 & {"保健食品", "普通食品", "美容抗衰"} and (
        _has(dimensions, "C2", "夸大功效", "夸大风险", "误导就医用药")
        or c3
        or _has(dimensions, "C8", "名人权威肖像语录访谈背书", "伪造检测报告证书")
    ):
        add("市场监管", "涉嫌保健食品/普通食品/美容服务虚假宣传、违法广告或消费欺诈")
    if c11 & {"药品", "医疗器械"}:
        add("药监", "内容涉及药品或医疗器械，需核查批准文号、经营资质与功效宣称")
    if (
        c11 & {"医疗服务"}
        or _has(dimensions, "C10", "延误诊疗停药恶化")
        or _has(dimensions, "C10", "公共卫生秩序")
        or _has(dimensions, "C4", "冒充专家")
    ):
        add("卫健", "涉及诊疗行为、用药建议、公共卫生或非法行医线索，需专业复核")
    if _has(dimensions, "C6", "AI换脸", "AIGC短视频/数字人", "拼接剪辑配音", "图文合成"):
        add("网信", "涉嫌利用 AI/合成技术制造虚假健康信息，需平台处置并核查深度合成标识")
    if _has(dimensions, "C7", "矩阵账号批量分发", "公域短视频平台", "电商直播", "私域社群", "社交图文"):
        add("网信", "内容在公开平台传播，存在账号矩阵或规模化扩散风险，需平台侧限流/辟谣")
    if serious and _has(dimensions, "C5", "商品带货") and _has(dimensions, "C7", "电商直播"):
        add("市场监管", "直播带货场景涉嫌虚假宣传、价格欺诈或侵害消费者权益，需平台与市场监管联动")
    if serious and _has(dimensions, "C3", "诱导购买商品") and (
        _has(dimensions, "C5", "商品带货", "私域转化") or _has(dimensions, "C4", "伪造机构")
    ):
        add("市场监管", "涉嫌以虚假健康信息销售商品或服务，需核查广告、价格与消费者权益问题")
    if serious and _has(dimensions, "C10", "群众财产损失") and (
        _has(dimensions, "C4", "冒用名人", "伪造机构")
        or _has(dimensions, "C6", "AI换脸", "AIGC短视频/数字人", "拼接剪辑配音", "图文合成")
    ):
        add("公安", "存在以虚假健康信息实施诈骗、非法集资或非法经营的可疑线索")
    if "侵害被冒用名人名誉信誉" in c10:
        add("网信", "内容冒用名人/权威人士形象，需协助被冒用人固定证据并投诉下架")
    if not reasons:
        add("网信", "网络健康信息存在失实风险，建议平台标注并转权威科普")

    routing = []
    for agency in AGENCY_ORDER:
        if agency not in reasons:
            continue
        meta = AGENCY_META[agency]
        routing.append(
            {
                "agency": meta["full"],
                "short": agency,
                "reasons": reasons[agency],
                "actions": list(meta["actions"]),
                "priority": "高" if risk.get("level") in {"重大", "较大"} else "中",
            }
        )

    actions: list[str] = []
    level = risk.get("level")
    if level == "重大":
        actions.extend(["立即固定证据（截图、录屏、原始链接、账号主页）", "24 小时内转办并同步平台紧急处置", "面向易感人群发布定向辟谣提示"])
    elif level == "较大":
        actions.extend(["72 小时内完成核实与转办", "平台限流/打标，发布科普纠正"])
    else:
        actions.extend(["平台标注争议信息", "通过科普内容进行温和纠错"])
    if _has(dimensions, "C10", "延误诊疗停药恶化"):
        actions.append("提示患者：切勿自行停药或换药，用药调整请咨询主治医生")
    if _has(dimensions, "C10", "群众财产损失"):
        actions.append("提示公众：不要向陌生账号转账，保留支付凭证，及时拨打 12315 或 110")
    if _has(dimensions, "C6", "AI换脸", "AIGC短视频/数字人"):
        actions.append("依据《互联网信息服务深度合成管理规定》要求平台核验并显著标识")
    if "侵害被冒用名人名誉信誉" in c10:
        actions.append("协助被冒用名人/机构固定证据，通过平台投诉与民事途径维权")
    if _has(dimensions, "C9", "老年群体"):
        actions.append("同步提醒老年人子女，加强家庭内部科普与劝阻")
    return routing, actions
