# 更新日志

本文件记录康谣智鉴（HealthRumor Guard）的版本变动点，按「新增 / 变更 / 修复 / 已知限制」分类，
并标注每项变动对应的入口文件，便于回溯与评审。

版本号约定：`health_rumor/__init__.py` 的 `__version__`、`data/taxonomy.json` 的 `version`
与研判结果 `meta.engine` 三处保持一致。

---

## [1.1.0] - 2026-12-08

本次发布包含两条主线：**知识库从 30 张扩容到 200 张**，以及**主张-证据两段式管线（实验，默认关闭）**。
两条主线都附带了盲测结果与诚实结论，详见文末「数据与评测」。

### 新增

| 变动点 | 说明 | 主要文件 |
|---|---|---|
| 主张-证据管线 | 把长文本拆成原子主张，逐主张取证与核验，再聚合回文档级 C1/C13；**实验特性，默认关闭** | `health_rumor/claim_pipeline.py`、`claim_llm.py`、`claim_policy.py` |
| 主张/证据数据模型 | `Claim`、`EvidenceSpan`、`ClaimVerdict`、`ClaimLedger`，以及无 LLM 时的启发式主张抽取 | `health_rumor/claims.py` |
| 证据提供者协议 | `EvidenceProvider` 抽象，内置 `local_kb` 与 `model_knowledge` 两种；预留外部搜索扩展点 | `health_rumor/evidence.py` |
| LLM 客户端 | 独立 HTTP 客户端，支持 `json_mode`、有限重试、超时与用量回传 | `health_rumor/llm_client.py` |
| 知识库 schema 与导入 | 卡片字段校验、ID 范围检查、重复检测、guard 语料与可信样例误命中检查 | `health_rumor/kb_schema.py`、`scripts/import_facts.py` |
| 知识库报表 | 主题配额、状态分布、陈旧卡（>18 个月未复核）统计与 Markdown 报告 | `scripts/kb_report.py`、`docs/reports/kb_report.md` |
| 健康主题词表 | 18 个健康主题的配额定义 | `data/knowledge/health_topics.json` |
| Guard 语料 | 防止“裸致癌/排毒”等宽泛模式误命中的负例集合 | `data/knowledge/guard_cases.jsonl` |
| 分批建设目录 | 三批候选卡的编写模板与工作流说明 | `data/knowledge/batches/` |
| Web「主张证据」页 | 新增标签页，展示每条主张的判定、语境标记（否定/转述）、中心度与逐条证据 | `static/index.html`、`static/app.js`、`static/styles.css` |
| CLI 模式开关 | `analyze` / `batch` 新增 `--mode legacy\|claims\|auto\|off\|always` | `cli.py` |
| LLM 检查脚本 | `check_llm.py` 新增 `--mode claims`，可校验两阶段链路是否连通 | `scripts/check_llm.py` |
| 盲测与回归集 | phase1（40）、phase2（60）、phase2b（40）盲测集，三批各 15 条回归集 | `data/eval/*.jsonl` |
| 文档 | 管线设计、证据优先级、扩容流程与盲测结论 | `docs/claim_pipeline.md`、`docs/kb_expansion.md`、`docs/reports/*` |

### 变更

| 变动点 | 变更前 | 变更后 | 主要文件 |
|---|---|---|---|
| 知识卡数量 | 30 张 | 200 张 active，覆盖 18 个健康主题 | `data/knowledge/facts.jsonl` |
| 知识卡字段 | id/title/topic/keywords/patterns/fact/explanation/sources/risk_tags/updated | 增加 `health_topics`、`aliases`、`status`、`card_version`、`reviewed_at`、`replaced_by`、`misinfo_examples`、`support_examples` | `health_rumor/retrieval.py` |
| 知识库加载 | 直接读取全部行 | 按 `status` 过滤（active/draft/retired），校验 ID 唯一性、字段类型，计算 sha256 指纹与总卡数 | `health_rumor/retrieval.py` |
| 检索打分 | `aliases` 不参与 | `aliases` 参与 BM25（权重 2）；命中排序增加 `fact.id` 稳定化 | `health_rumor/retrieval.py` |
| top-k 选取 | 直接截断 | 在 top_k 内**预留**最佳谣言命中与最佳支持命中，避免被 BM25 主题命中挤掉 | `health_rumor/retrieval.py` |
| 否定识别 | 少量否定词 + 窄窗口 | 扩展否定触发词（停药/伤肾/致癌等 20+），窗口 4→8 | `health_rumor/text.py` |
| 转述否定 | 不识别 | 识别“不能说/不能认为 X”这类辟谣转述，不当作断言 | `health_rumor/text.py` |
| 问句识别 | 只看向紧邻问号 | 识别“X 是真的吗？”这类问号不在紧邻位置的问句 | `health_rumor/text.py` |
| 证据强度 | 无该概念 | 新增 `evidence_strength=secondary`：仅凭模型内部知识的结论，风险上限 69（`CAP-模型知识`），置信度强制为「低」 | `health_rumor/risk.py`、`data/taxonomy.json` |
| 研判编排 | 单一管线 | 按 `mode` 在 `legacy` / `claims` 间路由，失败可按配置降级并记录 `fallback_reason` | `health_rumor/pipeline.py` |
| 结果 meta | engine 1.0.0，mode 两值 | engine 1.1.0；新增 `pipeline`、`claim_mode`、`fallback_reason`、`knowledge_version`、`knowledge_total_cards` | `health_rumor/pipeline.py` |
| `/api/health` | 模式、卡数 | 新增 `pipeline`、`claim_mode`、`claim_available`、`claim_max_claims`、`evidence_providers`、`knowledge_total_cards`、`knowledge_version` | `health_rumor/api.py` |
| `/api/knowledge` | 仅全文检索 | 支持 `health_topic` 过滤（先扩大检索再按主题筛选） | `health_rumor/api.py` |
| `/api/batch` | 固定上限 | claims 模式采用 `HRG_CLAIM_BATCH_MAX_ITEMS`（默认 20） | `health_rumor/api.py` |
| LLM 配置 | timeout/temperature 直接转型 | 统一为带范围钳制的 `_env_int/_env_float/_env_bool`；新增 `HRG_LLM_JSON_MODE`、`HRG_LLM_RETRIES` | `health_rumor/config.py` |
| 新增 `ClaimSettings` | 无 | 12 个 claim 相关环境变量集中管理，默认全部关闭 | `health_rumor/config.py` |
| 分类体系 | 1.0.0 | 1.1.0，风险上限表新增 `model_knowledge_only: 69` | `data/taxonomy.json` |
| 数据校验脚本 | 固定文件列表 | 改为基于 `kb_schema`，新增 `--facts/--eval-dir/--strict`、必需评测文件检查、guard 语料与误命中检查 | `scripts/validate_data.py` |
| 评测脚本 | 无数据指纹 | 记录评测集 sha256 与 `mode`，便于复现 | `scripts/evaluate.py` |
| 测试规模 | 40 个用例 | 84 个用例（新增 claim/evidence/policy/schema/import/report/llm_client/evaluate 等） | `tests/` |

### 修复

- **检索命中被挤占**：BM25 主题命中原先把 top_k 占满，导致谣言/支持模式命中丢失，`best_misinfo()` 可能返回 None。
- **辟谣表述被误判为断言**：如“不能说隔夜菜致癌”曾被当作“隔夜菜致癌”。
- **问句漏判**：“拍打能治百病是真的吗？”这类问句此前未进入问句语境。
- **版本号不同步**：`health_rumor/__init__.py` 的 `__version__` 仍为 1.0.0，与 `meta.engine`（1.1.0）和 `taxonomy.version`（1.1.0）不一致，本次同步为 1.1.0。

### 兼容性说明

- **默认行为不变**：`HRG_CLAIM_MODE` 默认 `off`，不配置时研判走原 `legacy` 管线，输出结构与 1.0.0 兼容（仅新增字段）。
- 知识卡格式向后兼容：缺少新增字段的旧卡按默认值加载（`status=active`、`card_version=1`）。
- `retired` 卡不再进入检索，但保留在文件中用于追溯。

### 已知限制（不阻塞发布）

- **claims 管线没有跑赢 legacy+LLM**：phase2 C1 66.67% vs 68.33%，phase2b 65.00% vs 75.00%，因此默认关闭，保留作为扩展基座（见 `docs/claim_pipeline.md`）。
- **误导类召回仍为 0**：legacy 与 claims 均无法稳定识别“部分真实但夸大”的内容。
- **规则对同义改写脆弱**：phase1 盲测 C1 仅 47.50%，说明卡片数量已足够但模式覆盖不足。
- 模型内部知识只作为兜底证据，`citation=false`，不能单独产出“可信”结论。

### 数据与评测

| 指标 | legacy + LLM | claims + LLM |
|---|---:|---:|
| phase2 C1 准确率（60 条） | 68.33% | 66.67% |
| phase2b C1 准确率（40 条） | 75.00% | 65.00% |
| phase1 C1 准确率（40 条，无 LLM） | 47.50% | — |
| 回归集（旧 37 条 + 三批各 15 条） | 100% | — |

### 测试

```
python -m unittest discover -s tests    # 84 passed
python scripts/validate_data.py         # 通过
```
