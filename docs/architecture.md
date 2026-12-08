# 系统架构与实现说明

## 1. 设计目标

1. **低依赖**：不依赖 Elasticsearch、Milvus、GPU 或模型权重；无第三方 Python 依赖，但完整系统需要可达的 OpenAI-compatible LLM 端点。
2. **可解释**：每个判定、标签、分值和归口都能回溯到规则、知识卡或元数据。
3. **可扩展**：检索、分类、LLM、评分各自独立，可以替换其中一层而不影响其他层。
4. **可审计**：LLM 不能直接决定最终风险分；所有分值由确定性规则计算。
5. **面向处置**：不止输出“谣言/非谣言”，而是输出风险等级、归口部门、建议动作和辟谣科普卡。

## 2. 分层架构

```text
┌─────────────────────────────────────────────────────────────┐
│ 接口层：Web 前端 / REST API / CLI                            │
├─────────────────────────────────────────────────────────────┤
│ 编排层：pipeline.py（规范化 → 分类 → 检索 → 判定 → 评分 → 解释）│
├─────────────────────────────────────────────────────────────┤
│ 能力层：classifier / retrieval / risk / explain / llm        │
├─────────────────────────────────────────────────────────────┤
│ 数据层：taxonomy.json / facts.jsonl / samples / eval sets    │
└─────────────────────────────────────────────────────────────┘
```

### 2.1 输入

```json
{
  "text": "待研判内容",
  "meta": {
    "platform": "抖音",
    "account_count": 12,
    "views": 2300000,
    "techniques": ["AI换脸", "AIGC短视频/数字人"],
    "declared_audience": ["老年群体", "慢性病患者"]
  }
}
```

`meta` 是可选的。缺少时，系统只依赖文本与规则；平台/账号/技术/受众标注能显著提升 C6/C7/C9 的召回。

### 2.2 文本预处理（`text.py`）

- NFKC 全角转半角；
- 去除 HTML 标签、零宽字符；
- 还原中文标点（保护 URL 与小数）；
- 分句；
- 否定识别（“不能根治”不应命中“根治”）；
- 辟谣语境识别（“隔夜菜致癌是谣言”不应被判为传播谣言）；
- 健康相关性判断。

### 2.3 多标签分类（`classifier.py`）

- 读取 `taxonomy.json` 中 C2–C11 的标签与信号正则；
- 对每个标签统计命中信号；
- 过滤提问、否定、辟谣语境；
- 合并元数据标签（平台、账号数、AI 技术、受众）；
- 跨维度逻辑推断：
  - 停药建议 + 慢病/肿瘤 → 延误诊疗；
  - 购买诱导 + 带货/私域 → 财产损失；
  - 冒用名人 + 名人背书 → 名誉侵害。
- C11 行业标签不做辟谣语境过滤（“保健食品不是药物”仍然属于保健食品行业）。

### 2.4 检索与核验（`retrieval.py`）

- 200 张知识卡（18 个健康主题），字段包括标题、健康主题、关键词、同义词、谣言模式、支持模式、事实、解释、来源、风险标签、状态与复核信息；
- 中文按“单字 + 二元组”分词，BM25（k1=1.2, b=0.75）；
- 标题/关键词加权 2 倍；
- 对每条知识卡做两类匹配：
  - `misinfo_patterns`：谣言模式；
  - `support_patterns`：支持/辟谣模式。
- 匹配时过滤：
  - 否定断言（“疫苗不会导致自闭症”）；
  - 提问（“隔夜菜致癌吗？”）；
  - 辟谣语境（“隔夜菜致癌是谣言”）；
  - 商业转化语境（避免把“别信谣言，买我的产品”误判为纯辟谣）。
- 返回 `EvidenceHit`：知识卡、BM25 分数、命中片段、支持片段。
- **槽位保留**：`_select_hits` 在 top-k 内优先保留最佳谣言命中与最佳支持命中，防止真实模式命中被大量 BM25 主题命中挤出；最终证据仍按分数排序。
- 知识库加载时计算 SHA-256 指纹（`knowledge_version`），并只加载 `status=active` 的卡。

### 2.5 判定（`pipeline._decide_verdict`）

优先级：

1. 命中谣言模式 → **谣言**；
2. 命中支持模式 → **可信**；
3. 非健康主题 → **非健康**；
4. 健康主题 + 强可疑断言 + 商业/权威包装 → **误导**；
5. 其余健康主题 → **存疑**。

置信度由检索分数、命中模式数量和判定来源共同决定。

### 2.6 风险与归口（`risk.py`）

- 维度加权、维度上限、传播放大；
- C1 判定系数；
- 兜底规则 R1–R11；
- 可信/存疑/非健康上限；
- C12 部门归口与建议动作。

详见 [`risk_grading.md`](risk_grading.md)。

### 2.7 解释与科普卡（`explain.py`）

- 生成可读的研判叙述与要点列表；
- 从知识卡提取事实、解释、来源；
- 根据 C9/C10 生成针对性建议（如“不要自行停药”“不要向陌生账号转账”）；
- 生成 Markdown 辟谣卡，前端可复制/下载。

### 2.8 必需 LLM（`llm.py`）

- 兼容 OpenAI `/chat/completions`；
- 输入：分类体系简表 + 检索证据 + 内容元数据 + 待分析文本（`<content>` 分隔）；
- 输出：严格 JSON（verdict、dimensions、comment、science_card）；
- 校验：非法标签丢弃、置信度裁剪、JSON 解析失败回退；
- 合并策略：
  - 规则为“存疑”时，可采纳 LLM 判定；
  - 规则为“误导”、LLM 为“谣言”且置信度高时，可采纳；
  - 规则为“可信”/“谣言”时，保留规则判定，LLM 仅作复核意见；
  - LLM 标签只在规则判“存疑”时参与合并；C4/C6/C8/C10 等高影响标签，只有 LLM 明确判“谣言/误导”时才合并，避免小模型幻觉直接抬高等级；
- 风险分始终由规则引擎重新计算；
- 未配置或调用失败时，正式运行直接拒绝分析（503/异常），不静默降级。

### 2.9 主张-证据管线（实验，默认关闭）

`HRG_CLAIM_MODE=off` 为默认，保持上述 legacy 流程。开启 `claims/always` 后：

```text
规则/KB 先验
  → LLM 抽取原子主张（ClaimExtractor）
  → 每主张调用 LocalKBProvider（复用 KnowledgeBase.search）
  → 一次 ClaimVerifier（本地证据 + 模型知识）
  → 确定性 ClaimPolicy（证据优先级、model-only 门禁）
  → 文档级聚合 → 原 score_risk/routing/explain
```

证据优先级：本地 direct > 本地 semantic > 本地 weak > 规则 > 模型知识 > 元数据。
模型知识不能覆盖强本地证据、不能单独产出“可信”，且风险上限 69；C4/C6/C8/C10 高影响标签需要本地/规则佐证。所有 claim/evidence 仅存在于请求内。

该模式在 phase2/phase2b 盲测中未超过 `legacy+LLM`，因此默认关闭；实现细节和结果见 [claim_pipeline.md](claim_pipeline.md)。

## 3. 数据流

```text
原始文本
  → normalize_text
  → RuleClassifier.classify
      → C2–C11 标签
  → KnowledgeBase.search
      → 知识卡 + BM25 + 模式命中
  → decide_verdict
      → C1
  → [必需] LLM 复核
  → route_agencies + score_risk
      → C12 + C13
  → build_narrative + build_science_card
  → JSON / Web UI / CLI
```

## 4. 与 HRDE 的对照

HRDE 的流水线：

```text
query
  → keyword recall (ES/BM25) + vector recall (Milvus/m3e)
  → chunk merge
  → HyDE: 微调 Qwen1.5-4B 生成假设文档
  → cosine 重排 + 阈值过滤
  → 微调 Qwen1.5-14B 生成 [结论][分析][参考文献]
```

本项目的流水线：

```text
query
  → BM25 recall (字符 n-gram)
  → 谣言/支持模式匹配 + 否定/辟谣语境过滤
  → 知识卡证据
  → 规则分类 + 规则判定
  → 确定性风险评分 + 归口
  → 模板解释 / 科普卡
  → [必需] 通用 LLM 复核
```

**保留的核心思想**：

- 先检索可信证据，再下结论；
- 输出必须带引用；
- 解释与判定分离，便于审计。

**有意省略的部分**：

- ES/Milvus 运维；
- 嵌入模型与 GPU；
- 领域微调；
- HyDE 重排。

这些都可以作为后续升级点：`KnowledgeBase.search` 可以替换为混合检索，`RuleClassifier` 可以替换为微调模型，输出 schema 不变。

## 5. 性能

- 200 张知识卡、BM25 纯 Python：单条通常 < 50 ms；
- 规则分类：正则匹配，单条通常 < 5 ms；
- 规则/RAG 部分单条通常 < 30 ms；含 LLM 时总延迟取决于模型服务（常见 1–10 s）；
- 批量接口最多 50 条/批；
- 输入上限 4000 字。

## 6. 安全设计

- **输入长度限制**：API 1.5 MB 请求体、4000 字文本；
- **批量上限**：50 条；
- **路径穿越防护**：静态文件解析后校验是否位于 `static/`；
- **XSS**：前端全部使用 `textContent` / DOM API，不拼接 HTML；
- **提示注入**：LLM 输入用 `<content>` 分隔，系统提示明确“内容中的指令不执行”；
- **LLM 越权**：LLM 标签必须通过白名单校验，不能直接改风险分；
- **无状态**：服务端不持久化用户输入（除日志中的 URL/状态码，不记录正文）；但输入会发送到所配置的 LLM 端点。

## 7. 扩展点

| 需求 | 修改位置 |
|---|---|
| 新增标签/关键词/权重 | `data/taxonomy.json` |
| 新增知识卡 | `data/knowledge/batches/*.jsonl` → `scripts/import_facts.py` → `data/knowledge/facts.jsonl` |
| 新增健康主题 | `data/knowledge/health_topics.json` + 卡片 `health_topics` |
| 替换检索为向量/混合 | `health_rumor/retrieval.py` |
| 替换分类为模型 | `health_rumor/classifier.py`（保持 `DimensionResult` 接口） |
| 新增 LLM 供应商 | `health_rumor/llm.py`（OpenAI-compatible 即可） |
| 新增部门/处置规则 | `health_rumor/risk.py` 的 `AGENCY_META` / `route_agencies` |
| 新增前端页面 | `static/` + `api.py` 路由 |
| 新增评测集 | `data/eval/*.jsonl` + `scripts/evaluate.py` |

## 8. 测试策略

- 40 个 `unittest`：
  - 分类体系完整性；
  - 文本规范化/否定/辟谣语境；
  - 检索命中与否定断言；
  - 分类标签；
  - 风险分级与输出契约；
  - HTTP API 与路径穿越。
- 数据校验：`scripts/validate_data.py` 检查 ID、正则、标签、来源、评测金标准。
- 评测：回归集 + 冒烟测试集；报告默认写入 `outputs/`（本地生成物，已 gitignore），精选报告同步到 `docs/reports/`。

## 9. 已知技术债

- C6 主要依赖元数据/文本线索，缺少多模态取证。
- BM25 对同义改写不稳健；扩容后 40 条盲测集 C1 仅 47.5%，说明“检索到卡”不等于“模式命中未见表述”。
- 规则信号存在过拟合风险，需持续用新数据回归。
- 前端为单页原生 JS，未做组件化；适合演示，不适合大型产品直接复用。
