# 康谣智鉴 · HealthRumor Guard

**AI 赋能健康科普网络谣言检测、C1–C13 多维标注与风险分级处置系统**

输入一条健康类短视频文案、直播话术或图文，系统输出：

- **C1 真实性判定**：谣言 / 误导 / 存疑 / 可信 / 非健康
- **C2–C12 多维标签**：内容形式、行为诱导、身份伪装、牟利动机、制假技术、传播载体、包装策略、易感受众、危害后果、涉事行业、监管归口
- **C13 风险等级**：重大 / 较大 / 一般 / 低
- **可追溯证据**：命中的可信知识卡、原文表述与官方来源
- **处置建议**：转办部门、平台动作、公众提示
- **辟谣科普卡**：可直接复制、下载 Markdown 的反谣言文案

项目参考 [HRDE](https://github.com/hush-cd/HRDE)（arXiv:2407.00668）的「检索增强 + 可解释输出」思路，但针对比赛/实践场景做了轻量化与扩展：**大模型为必需组件，规则 + RAG 提供证据与评分护栏；无第三方 Python 依赖，规则/RAG 组件可离线运行，完整系统需 LLM**。

![研判结果页](docs/assets/ui-result.png)

> 截图为本地 Ollama `qwen2.5:3b` 的真实运行结果；实际判定质量取决于所接入的模型与知识库。

---

## 目录

- [为什么做这个项目](#为什么做这个项目)
- [核心能力](#核心能力)
- [快速开始](#快速开始)
- [系统架构](#系统架构)
- [C1–C13 分类体系](#c1c13-分类体系)
- [风险分级规则](#风险分级规则)
- [评测结果](#评测结果)
- [接入大模型（必需）](#接入大模型必需)
- [API 与命令行](#api-与命令行)
- [项目结构](#项目结构)
- [数据与来源](#数据与来源)
- [安全、隐私与免责声明](#安全隐私与免责声明)
- [局限与路线图](#局限与路线图)
- [参考](#参考)
- [许可](#许可)

---

## 为什么做这个项目

健康类谣言正在从“图文谣言”升级为“AI 换脸 + 数字人 + 矩阵账号 + 直播带货”的组合拳：

- 一段伪造院士形象的短视频，可以在几小时内通过几十个账号触达数百万老年人和慢病患者；
- “根治糖尿病、停掉降压药、饿死癌细胞”等话术，直接威胁规范诊疗；
- 普通内容审核只能判断“是否违规”，很难回答“错在哪、危害多大、该转给谁、如何科普”。

现有研究（如 HRDE）已经证明：**检索增强 + 大模型解释**可以显著提升中文健康谣言检测效果。但在实际落地中，ES/Milvus/向量模型/微调大模型的部署成本较高，且输出往往只有“谣言/非谣言”二元结论。

**康谣智鉴**把问题拆成三层：

1. **事实层**：这条内容与可信知识是否冲突？（C1）
2. **结构层**：它用了什么话术、身份、技术、渠道和受众策略？（C2–C12）
3. **处置层**：综合危害与放大因素，应该定什么级别、转给谁、怎么辟谣？（C13 + 科普卡）

---

## 核心能力

| 能力 | 说明 |
|---|---|
| 多维标注 | C1–C13，覆盖内容、行为、主体、技术、传播、受众、危害、行业、归口、等级 |
| 规则 + RAG | 200 张可信知识卡（18 个健康主题），BM25 字 n-gram 召回 + 谣言/支持模式匹配 + 否定与辟谣语境识别 |
| 可解释 | 每个标签给出命中词、来源（规则/元数据/推断/AI）与知识卡引用 |
| 风险分级 | 维度加权 + 传播放大 + 兜底扶梯 + 上限约束，所有规则可回溯 |
| 监管归口 | 市场监管 / 药监 / 网信 / 卫健 / 公安，自动生成理由与建议动作 |
| 辟谣科普卡 | 事实核查、原因、建议、来源，一键复制/下载 |
| LLM 必需 | 必须接入 OpenAI-compatible 服务；LLM 做语义复核，最终分数仍由确定性引擎计算 |
| 低依赖 | 无第三方 Python 依赖；需可达的 LLM 端点，无需 ES/Milvus/GPU |
| 可测试 | 84 个单元/接口测试；数据校验、覆盖率与批量导入脚本；回归与冒烟评测脚本 |

---

## 文档导航

- [C1–C13 分类体系与标注指南](docs/taxonomy.md)
- [C13 风险分级规则](docs/risk_grading.md)
- [系统架构与实现说明](docs/architecture.md)
- [知识库扩容说明（30 → 200）](docs/kb_expansion.md)
- [主张-证据管线（实验模式）](docs/claim_pipeline.md)
- [知识库覆盖率报告](docs/reports/kb_report.md)
- [数据标注指南](docs/annotation_guide.md)
- [项目说明 / 答辩演示脚本](docs/项目说明.md)
- [本地 Ollama 配置与测试（Windows）](docs/ollama.md)

---

## 快速开始

### 0. 配置大模型（必需）

大模型是硬性依赖。未配置时 `app.py` / `cli.py` 会直接拒绝启动或研判，不会静默降级。

```bash
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
# 编辑 .env，至少填写：
# HRG_LLM_BASE_URL=https://api.deepseek.com/v1
# HRG_LLM_API_KEY=你的密钥
# HRG_LLM_MODEL=deepseek-chat
```

也可以使用本地 Ollama（需开启 OpenAI 兼容接口）：

```bash
ollama serve
ollama pull qwen2.5:7b
export HRG_LLM_BASE_URL="http://127.0.0.1:11434/v1"
export HRG_LLM_MODEL="qwen2.5:7b"
```

> 完整 Windows 步骤、常见报错与性能建议见 **[docs/ollama.md](docs/ollama.md)**。
>
> 仅测试/排障可临时设置 `HRG_ALLOW_DEGRADED=1` 使用规则+RAG；正式运行不要使用。

### 1. 启动 Web 界面

```bash
python app.py --port 8000
```

打开 <http://127.0.0.1:8000>。

也可以直接：

```bash
python cli.py serve --port 8000
```

### 2. 命令行研判

```bash
python cli.py analyze --text "高血压不用吃药，拍打就能根治" --platform 抖音 --accounts 12 --views 2300000
```

输出完整 JSON：

```bash
python cli.py analyze --text "隔夜菜致癌，千万别吃" --json
```

批量分析：

```bash
python cli.py batch --file data/samples/cases.jsonl --out outputs/batch_result.json
```

### 3. 运行测试与数据校验

```bash
python -m unittest discover -s tests -v
python scripts/validate_data.py
```

> 测试内部使用显式降级模式（`HRG_ALLOW_DEGRADED=1`）或 mock LLM，不需要真实 API Key；正式运行仍强制要求大模型。

### 4. 复现评测

```bash
python scripts/evaluate.py --no-llm
python scripts/evaluate.py --eval data/eval/test_set.jsonl --out outputs/test_report --no-llm
```

---

## 系统架构

```mermaid
flowchart LR
    A["输入文本 + 平台/账号/播放/技术标注"] --> B["文本规范化<br/>分句 · 否定 · 辟谣语境"]
    B --> C["规则多标签分类<br/>C2–C11"]
    B --> D["BM25 检索 + 谣言模式匹配<br/>200 张事实卡"]
    D --> E["C1 判定<br/>谣言/误导/存疑/可信/非健康"]
    C --> F["C13 风险评分<br/>加权 · 放大 · 兜底 · 上限"]
    E --> F
    D --> H["证据引用<br/>命中词 + 官方来源"]
    F --> G["C12 归口与处置建议"]
    F --> I["辟谣科普卡"]
    C --> J["可解释叙述"]
    E --> J
    G --> J
    K["必需大模型复核<br/>OpenAI-compatible"] --> C
    K --> E
    K --> J
```

### 与 HRDE 的关系

| 维度 | HRDE | 本项目 |
|---|---|---|
| 检索 | Elasticsearch BM25 + Milvus 向量 + HyDE 重排 | 纯 Python BM25（中文字符 n-gram）+ 模式匹配；无外部服务 |
| 生成 | 微调 Qwen1.5-14B，输出结论/分析/引用 | 规则/RAG + 必需通用 LLM；输出多维标签/分级/归口/科普卡 |
| 任务 | 中文健康谣言二分类 + 解释 | 五类判定 + C2–C12 多维标注 + C13 分级 + 处置 |
| 部署 | ES + Milvus + GPU + 模型权重 | Python 标准库 + 任意 OpenAI-compatible LLM；无需 ES/Milvus/GPU |
| 可审计 | 引用参考文献 | 每个标签和分值都有规则来源，风险分不直接由 LLM 决定 |

> 设计上保留了 HRDE 的核心思想：**先检索可信证据，再给结论和解释**。后续可以将 BM25 替换为 ES/Milvus，将规则分类器替换为微调模型，接口保持不变。

---

## C1–C13 分类体系

> 原始需求中 C11/C12 为连写。本项目按 **C11 涉事行业、C12 行业归口（监管部门）** 落地；如你的编码表定义不同，直接修改 `data/taxonomy.json` 即可，分类器、API、前端会自动适配。

| 编码 | 维度 | 标签 |
|---|---|---|
| **C1** | 判定结论 | 谣言 / 误导 / 存疑 / 可信 / 非健康 |
| **C2** | 内容形式 | 夸大功效 / 夸大风险 / 误导就医用药 / 伪科学概念 / 绝对化断言 |
| **C3** | 行为诱导 | 诱导购买商品 / 诱导停药换药 / 私域引流 / 线下引流 |
| **C4** | 身份伪装 | 无伪装（普通自媒体）/ 人设包装 / 冒用名人 / 冒充专家 / 伪造机构 |
| **C5** | 牟利动机 | 无明确牟利 / 商品带货 / 广告导流 / 私域转化 / 课程服务收费 |
| **C6** | 制假技术 | 无 / AI 换脸 / AIGC 短视频·数字人 / 拼接剪辑配音 / 图文合成 |
| **C7** | 传播载体 | 公域短视频平台 / 社交图文 / 电商直播 / 私域社群 / 矩阵账号批量分发 |
| **C8** | 包装策略 | 名人权威肖像语录访谈背书 / 伪造检测报告证书 / 患者见证现身说法 / 矩阵账号刷屏 / 情绪化标题党 |
| **C9** | 易感受众 | 普通大众 / 老年群体 / 慢性病患者 / 肿瘤患者 / 孕产妇婴幼儿家长 |
| **C10** | 危害后果 | 群众财产损失 / 延误诊疗停药恶化 / 侵害被冒用名人名誉信誉 / 公众恐慌 / 公共卫生秩序 |
| **C11** | 涉事行业 | 保健食品 / 药品 / 医疗器械 / 医疗服务 / 普通食品 / 美容抗衰 / 其他 |
| **C12** | 行业归口 | 市场监管 / 药监 / 网信 / 卫健 / 公安 |
| **C13** | 风险等级 | 重大 / 较大 / 一般 / 低 |

完整定义、标注边界、易混淆案例见 **[docs/taxonomy.md](docs/taxonomy.md)**；可直接用 Excel 打开的表格见 **[data/taxonomy.csv](data/taxonomy.csv)**。

---

## 风险分级规则

### 维度权重（封顶后计入）

| 维度 | 上限 | 主要计分项 |
|---|---:|---|
| C2 内容形式 | 12 | 误导就医用药 10、伪科学 7、夸大功效 6、夸大风险 5 |
| C3 行为诱导 | 10 | 诱导停药换药 10、诱导购买 8、私域引流 5 |
| C4 身份伪装 | 8 | 冒用名人 8、伪造机构 8、冒充专家 7 |
| C5 牟利动机 | 5 | 商品带货 5、广告导流 4、课程收费 4 |
| C6 制假技术 | 10 | AI 换脸 10、AIGC/数字人 7、拼接剪辑 5 |
| C7 传播载体 | 10 | 矩阵账号 10、电商直播 5、公域短视频 4 |
| C8 包装策略 | 10 | 名人权威背书 10、伪造报告证书 8、患者见证 5 |
| C9 易感受众 | 15 | 慢性病/肿瘤 10、老年 9、孕婴 8 |
| C10 危害后果 | 30 | 延误诊疗停药 24、财产损失 14、公卫秩序 14 |
| 传播放大 | 8 | 平台、账号数、播放量 |

总分 =（维度分 + 传播放大）× 判定系数，再应用兜底规则与上限，封顶 100。

判定系数：谣言 1.0、误导 0.9、存疑 0.65、可信 0.2、非健康 0.05。

### 等级阈值

| 等级 | 分数 | 处置响应 |
|---|---:|---|
| 重大 | ≥ 75 | 立即转办 + 平台处置 + 全网辟谣 + 持续监测 |
| 较大 | 50–74 | 限流/打标 + 转办核查 + 科普纠正 |
| 一般 | 25–49 | 平台标注 + 科普提示 |
| 低 | 0–24 | 常规科普 / 无需处置 |

### 兜底规则（节选）

- **R1**：诱导停药/换药 + 慢病/肿瘤患者 + 延误诊疗 → 至少重大
- **R2**：AI 伪造权威背书 + 商业转化 → 至少重大
- **R3**：矩阵账号 + 易感人群 → 至少较大
- **R4**：老年带货 + 财产损失 → 至少较大
- **R5**：公共卫生 + 母婴 → 至少较大
- **R6**：AI 生成 + 功效夸大 + 带货 → 至少较大
- **R7**：公众恐慌 + 传播规模 ≥ 10 万 → 至少一般
- **R8**：冒用名人/伪造机构 + 带货 + 财产损失 → 至少重大
- **R9**：已确认健康失实 + 公开传播 → 至少一般
- **R10**：谣言 + 带货 + 财产损失 → 至少较大
- **R11**：存疑 + 慢病/肿瘤 + 可疑断言 → 至少一般
- **R12**：公众恐慌 + 易感人群 + 百万级传播 → 至少较大

上限：可信（无营销）≤24、可信（有营销）≤49、存疑≤69、非健康≤10。

完整分值表、规则伪代码与示例见 **[docs/risk_grading.md](docs/risk_grading.md)**。

---

## 评测结果

> 说明：以下均为**内部小样本**评测，不是独立随机基准，也不能代表真实线上泛化性能。规则在回归集上迭代过，100% 不等于真实准确率。当前指标为 `--no-llm` 的**规则+RAG 基线**；LLM 模式需配置真实模型后另行复测。

| 评测集 | 样本 | C1 准确率 | C1 Macro-F1 | C2–C11 Micro-F1 | C13 准确率 | 说明 |
|---|---:|---:|---:|---:|---:|---|
| 回归集 `eval_set.jsonl` | 37 | 100.00% | 100.00% | 92.72% | 100.00% | 规则开发中反复使用，**非独立** |
| 冒烟测试集 `test_set.jsonl` | 12 | 100.00% | 100.00% | 90.23% | 100.00% | 新表述小样本，覆盖典型场景 |
| 首轮留出集（修复后转为开发集） | 18 | 83.33% | 48.00% | 87.91% | 77.78% | 修复健康词典后；首轮未调参时 C1 仅 38.89% |
| 扩容盲测集 `phase1_heldout.jsonl` | 40 | 47.50% | 42.22% | 64.35% | 57.50% | 200 张卡、未参与调参；Hit@1 61.54% / Hit@3 80.77%，暴露规则对未见表述脆弱 |

> 扩容盲测集在 200 张卡建设前冻结，开发期间未运行分析器，最终只运行一次；结果未用于回改规则。它说明“检索能找到相关卡”与“模式能命中未见表述”之间仍有明显差距，下一步应优先做同义改写扩增、语义复核与 LLM 难例评估。
>
> 实验性主张-证据管线另做 phase2/phase2b 两次盲测：claims+LLM 的 C1 分别为 66.67% / 65.00%，均低于 legacy+LLM 的 68.33% / 75.00%；因此该管线默认关闭，结果和限制见 [docs/claim_pipeline.md](docs/claim_pipeline.md)。

**开发日志（重要）**：首轮 18 条留出集在未调参时 C1 准确率只有 **38.89%**，主要原因是健康相关性词典过窄（“阿司匹林”“隔夜菜”“头孢”等被判为非健康）与知识卡覆盖不足。修复系统性词典/知识卡问题后，同一集合（此时已转为开发集）升至 83.33%。这说明：

- 规则系统对**未见表述**仍然脆弱；
- 100% 的回归指标不能当作泛化能力；
- 后续需要数据扩增、向量召回、LLM 复核与人工在环。

扩容到 200 张卡后，新的 40 条盲测集 C1 仅为 **47.50%**（Hit@1 61.54%、Hit@3 80.77%）。检索通常能找到相关卡，但正则模式对换了说法的文本命中不足，说明下一阶段应优先扩充模式/同义表达并引入语义复核，而不是继续单纯增加卡片数量。

逐条结果与混淆矩阵：

- [`docs/reports/eval_report.md`](docs/reports/eval_report.md)
- [`docs/reports/test_report.md`](docs/reports/test_report.md)
- [`docs/reports/heldout_report.md`](docs/reports/heldout_report.md)（首轮留出集，C1 38.89%）
- [`docs/reports/heldout_dev_report.md`](docs/reports/heldout_dev_report.md)（修复后转开发集，C1 83.33%）

---

## 接入大模型（必需）

系统不会在缺少大模型时静默运行。必须配置一个 OpenAI-compatible 服务；规则 + RAG 负责检索证据、可解释标签与确定性评分，大模型负责语义复核和复杂语境判断。

启动时会校验配置是否完整；实际连通性在首次研判时校验，连接失败会返回 503，而不是静默降级。

```bash
cp .env.example .env
# 编辑 .env 后启动
python app.py
```

也可以直接用环境变量：

```bash
export HRG_LLM_BASE_URL="https://api.deepseek.com/v1"
export HRG_LLM_API_KEY="sk-..."
export HRG_LLM_MODEL="deepseek-chat"
python app.py
```

Windows PowerShell：

```powershell
$env:HRG_LLM_BASE_URL="https://api.deepseek.com/v1"
$env:HRG_LLM_API_KEY="sk-..."
$env:HRG_LLM_MODEL="deepseek-chat"
python app.py
```

也支持本地 Ollama 等兼容端点（Base URL 指向其 `/v1`）。

**LLM 的边界**：

- 必需，但只输出结构化建议标签、复核意见和科普卡素材；
- 标签必须来自分类体系，非法标签会被丢弃；
- 最终风险分仍由规则评分器计算，LLM 不能直接改分；
- LLM 标签只在规则判“存疑”时参与合并；身份/AI/包装/危害等高影响标签，只有 LLM 明确判“谣言/误导”时才合并，避免小模型幻觉直接抬高等级；
- 输入用 `<content>` 分隔，并明确要求忽略内容中的指令，降低提示注入风险；
- 调用失败时正式运行直接返回 503/报错，**不会**悄悄退回规则模式；
- 实验性 `HRG_CLAIM_MODE=claims/always` 会额外做“主张抽取 + 主张核验”两次 LLM 调用，并输出 `claim_ledger`；该模式默认关闭，因为 phase2/phase2b 盲测未超过 `legacy+LLM`。详见 [docs/claim_pipeline.md](docs/claim_pipeline.md)。

---

## API 与命令行

### HTTP API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查、模式、知识卡数量 |
| GET | `/api/taxonomy` | C1–C13 分类体系 |
| GET | `/api/meta` | 可选平台、技术、受众 |
| GET | `/api/samples` | 演示案例 |
| GET | `/api/knowledge?q=高血压` | 检索知识库 |
| POST | `/api/analyze` | 单条研判 |
| POST | `/api/batch` | 批量研判（≤50 条） |

> 大模型未配置或调用失败时，`/api/analyze`、`/api/batch` 返回 **503**（错误码 `LLM_UNAVAILABLE`），不会静默降级。`/api/health` 会报告 `llm_required`、`llm_enabled`、`llm_model`。

示例：

```bash
curl -X POST http://127.0.0.1:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"text":"高血压不用吃药，拍打就能根治","meta":{"platform":"抖音","account_count":12,"views":2300000}}'
```

响应核心字段：

```json
{
  "verdict": {"label": "谣言", "confidence": 0.92, "source": "rag"},
  "risk": {"score": 100, "level": "重大", "factors": [], "adjustments": []},
  "dimensions": {"C2": {"labels": []}, "C12": {"labels": []}},
  "evidence": {"matched": []},
  "routing": [{"agency": "公安机关", "reasons": [], "actions": []}],
  "actions": [],
  "science_card": {"title": "", "markdown": ""},
  "meta": {"mode": "rules+rag", "elapsed_ms": 3, "disclaimer": ""}
}
```

### CLI

> 以下命令默认调用大模型；未配置会报错并给出配置提示。仅测试/排障可加 `--no-llm`。

```bash
python cli.py analyze --text "..." --platform 抖音 --accounts 12 --views 2300000
python cli.py batch --file data/samples/cases.jsonl --out outputs/batch_result.json
python cli.py knowledge --query 高血压
python cli.py serve --port 8000
```

---

## 项目结构

```text
.
├── app.py                      # Web 服务入口
├── cli.py                      # 命令行工具
├── health_rumor/
│   ├── taxonomy.py             # C1–C13 体系加载
│   ├── text.py                 # 规范化/分句/否定/辟谣语境
│   ├── classifier.py           # C2–C12 多标签规则分类
│   ├── retrieval.py            # BM25 + 谣言模式匹配
│   ├── risk.py                 # C13 分级 + C12 归口
│   ├── explain.py              # 叙述 + 辟谣科普卡
│   ├── llm.py                  # 旧版大模型复核
│   ├── llm_client.py           # 可复用 OpenAI-compatible 客户端
│   ├── claims.py               # 主张/证据/账本数据模型与启发式抽取
│   ├── claim_llm.py            # 主张抽取/核验 prompt 与校验
│   ├── claim_policy.py         # 证据优先级与确定性聚合
│   ├── evidence.py             # EvidenceProvider（local_kb/model_knowledge）
│   ├── claim_pipeline.py       # 主张-证据编排（实验）
│   ├── pipeline.py             # 主流水线（legacy/claims 模式）
│   └── api.py                  # 标准库 HTTP API
├── data/
│   ├── taxonomy.json           # 分类体系（可编辑）
│   ├── taxonomy.csv            # 分类体系 Excel 版
│   ├── knowledge/facts.jsonl   # 200 张可信知识卡
│   ├── knowledge/health_topics.json # 18 个健康主题与阶段目标
│   ├── knowledge/batches/      # 分批候选卡（导入前校验）
│   ├── samples/cases.jsonl     # 12 条演示案例
│   └── eval/                   # 回归、冒烟、三批回归与扩容盲测集
├── static/                     # 零依赖前端
├── tests/                      # 84 个单元/接口测试
├── scripts/
│   ├── evaluate.py             # 评测脚本
│   ├── check_llm.py            # 大模型连通性自检
│   ├── validate_data.py        # 数据一致性校验（schema/重复/guard）
│   ├── kb_report.py            # 知识库覆盖率、去重、复核报告
│   ├── import_facts.py         # 批次校验与安全导入
│   └── ui_check.js             # 可选：Playwright 浏览器自检
├── docs/                       # 分类、分级、标注、架构、项目说明
│   ├── assets/ui-result.png    # README 截图
│   └── reports/                # 评测报告（Markdown）
└── outputs/                    # 本地运行产物（已 gitignore，不上传）
```

---

## 数据与来源

- **知识卡**：200 张，按心脑血管、内分泌、肿瘤、呼吸、消化、肾泌尿、妇产、儿童、老年、营养、保健食品、用药安全、疫苗、中医、美容、心理、环境、骨骼口腔五官 18 个主题建设；其中 30 张为初始 MVP 卡，170 张为第一阶段扩容卡。
- **来源**：国家市场监督管理总局、国家卫生健康委、国家药监局、中国疾控中心、中国营养学会、国家心血管病中心、国家癌症中心、科普中国、中国互联网联合辟谣平台、WHO、Cochrane 等机构官网/公开指南。
- **演示文本**：均为合成的虚构案例；涉及人物均标注“虚构”，不对应真实个人。
- **不含真实患者数据**，不上传用户输入到外部服务（除非主动配置 LLM）。

> 知识卡中的外部链接以机构官网/公开指南为主，具体页面可能随机构改版而变化；引用时请以最新官方文本为准。

---

## 安全、隐私与免责声明

- **输入会发送到所配置的 LLM 端点**；请选择合规、可信的服务商，并遵守其数据与隐私政策。未配置 LLM 时系统拒绝运行。
- 前端所有动态内容使用 `textContent` 渲染，避免把模型输出当作 HTML 执行。
- API 限制请求体大小、批量条数与输入长度；静态文件做了路径穿越校验。
- **本系统输出为 AI 辅助研判结果，仅供科普与监管线索初筛参考，不替代医生诊断、监管部门认定或司法裁判。**
- 风险等级是规则评分，不是法律定性；涉及具体处置请以主管部门意见为准。

---

## 局限与路线图

**当前局限**

- 规则分类对未见表述敏感；冒烟测试中 C2 召回约 56%、C11 约 62%。
- 知识库已扩到 200 张，但盲测显示规则对未见表述仍然脆弱，长尾主题和同义改写覆盖不足。
- 主张-证据管线已实现为实验模式，默认关闭（`HRG_CLAIM_MODE=off`）；phase2/phase2b 盲测未超过 `legacy+LLM`，暂不默认启用，详见 [docs/claim_pipeline.md](docs/claim_pipeline.md)。
- 纯文本分析；C6 的 AI 换脸/数字人判断依赖用户标注或文本线索，未做图像/视频取证。
- BM25 对同义改写、口语化表达不如向量检索稳健。
- 风险权重与兜底规则来自专家经验，尚未经过监管/临床大样本验证。
- 强依赖 LLM：会增加延迟、费用与数据出境/隐私风险；LLM 服务不可用时系统按设计拒绝分析。

**路线图**

1. **数据**：扩增标注集，建立标注规范与双人一致性评估。
2. **检索**：接入 embedding + 向量库，复现 HRDE 的混合召回 + 重排。
3. **模型**：用标注数据微调小模型，LLM 仅做难例复核与科普文案。
4. **多模态**：视频抽帧、人脸/声音伪造检测、账号矩阵图谱。
5. **产品**：人工复核工作台、批量工单、监管转办接口、辟谣素材库。
6. **评估**：与平台/监管部门合作，建立独立盲测集与处置效果指标。

---

## 参考

- HRDE: *Retrieval-Augmented Large Language Models for Chinese Health Rumor Detection and Explainability* — [arXiv:2407.00668](https://arxiv.org/abs/2407.00668) · [GitHub](https://github.com/hush-cd/HRDE) · [HealthRCN 数据集](https://huggingface.co/datasets/Hush-cd/HealthRCN)
- 国家市场监督管理总局：<https://www.samr.gov.cn/>
- 国家卫生健康委：<http://www.nhc.gov.cn/>
- 国家药品监督管理局：<https://www.nmpa.gov.cn/>
- 中国疾病预防控制中心：<https://www.chinacdc.cn/>
- 中国互联网联合辟谣平台：<https://www.piyao.org.cn/>
- 科普中国：<https://www.kepuchina.cn/>
- 世界卫生组织：<https://www.who.int/zh/>

---

## 许可

代码采用 MIT License，见 [LICENSE](LICENSE)。知识卡引用的官方文献、指南与网页内容版权归原机构所有，本项目仅作研究/教学/公益科普用途；引用时请遵循原机构的使用条款。

> 如果这个项目对你有帮助，欢迎在比赛/课程报告中注明参考了 HRDE 的检索增强思路，并保留本项目对 C1–C13 分级处置的扩展说明。
