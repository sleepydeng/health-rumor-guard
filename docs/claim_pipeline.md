# 主张-证据管线（实验模式）

> 状态：**实验，默认关闭**（`HRG_CLAIM_MODE=off`）。  
> 2026-12 的 phase2 / phase2b 盲测显示，该管线没有跑赢现有 `legacy + LLM`，因此不建议在生产默认启用；保留用于审计算法、后续外接搜索/事实核查 Provider 的扩展基础。

## 1. 为什么做

200 张知识卡把“覆盖数量”补上后，phase1 盲测 C1 仍只有 47.5%。原因是检索能找到相关卡，但正则/词典对换了说法的文本命中不足。主张-证据管线试图把“检测一条长文本”拆成：

```text
文本
  → 规则分类 + 本地 KB 全文档检索（旧先验）
  → LLM 抽取原子主张
  → 每个主张调用 EvidenceProvider 取证（当前：local_kb / model_knowledge）
  → LLM 逐主张核验（一次调用）
  → 确定性证据优先级策略
  → 文档级聚合 → 规则风险评分 → 归口/科普卡
```

## 2. 证据优先级

```text
local_kb direct (100)
  > local_kb semantic (90)
  > local_kb weak (40)
  > rules (30)
  > model_knowledge (20)
  > metadata (10)
```

- 只有 `direct` / `semantic` 本地证据是决定性的；强本地证据存在时，LLM 不能翻转 C1。
- `model_knowledge` 只在无决定性本地证据时参与；`citation=false`、`sources=[]`，不得伪造 URL 或官方来源。
- 模型知识不能单独产出“可信”，会被强制降为“存疑”；模型知识驱动的结论风险上限 69。
- C4/C6/C8/C10 高影响标签只有在文档判定为谣言/误导且有规则/本地证据佐证时才允许合并；模型知识不能单独抬高这些标签。
- C13 始终由 `score_risk` 计算，LLM 不输出风险分。

## 3. 关键对象

- `Claim`：主张文本、类型、实体、健康主题、否定/转述/提问语境、中心度、检索 query。
- `EvidenceSpan`：来源类型（local_kb/model_knowledge/rules/metadata）、stance、strength、authority、citation、fact_id、sources。
- `ClaimVerdict`：单主张 C1、置信度、证据引用、policy、是否本地决定性。
- `ClaimLedger`：请求级账本，含 claims/evidence/claim_verdicts/聚合结果；不持久化、不写日志。

## 4. 模式与配置

| Env | 默认 | 说明 |
|---|---|---|
| `HRG_CLAIM_MODE` | `off` | `off` 旧管线；`claims`/`always` 启用；`auto` 本地有强证据时走旧管线 |
| `HRG_CLAIM_MAX` | 5 | 每文档最多主张数 |
| `HRG_CLAIM_MAX_QUERIES` | 3 | 每主张最多检索 query |
| `HRG_CLAIM_TOP_K` | 3 | 每个 query 的本地 KB top-k |
| `HRG_CLAIM_EVIDENCE_MAX` | 6 | 每主张证据上限 |
| `HRG_CLAIM_MAX_LLM_CALLS` | 2 | 抽取 + 核验 |
| `HRG_CLAIM_BATCH_MAX_ITEMS` | 20 | claim 模式批量上限 |
| `HRG_MODEL_ONLY_RUMOR_CONF` | 0.8 | 模型知识单独判谣言的最低置信度 |
| `HRG_KB_SEMANTIC_MIN_SCORE` | 0.25 | 弱本地命中升级为语义证据的阈值 |
| `HRG_CLAIM_MERGE_DIMENSIONS` | 0 | 默认不让 LLM 改写 C2–C11 |
| `HRG_EVIDENCE_PROVIDERS` | `local_kb,model_knowledge` | 未来可加 `search` |

LLM 未配置或 `--no-llm` 时，claim 模式使用启发式主张抽取 + 本地证据的确定性路径；正式运行仍要求 LLM，调用失败返回 503。

## 5. 盲测结果（诚实记录）

### phase2（60 条，实现前冻结，仅诊断）

| 指标 | legacy + LLM | claims + LLM |
|---|---:|---:|
| C1 准确率 | 68.33% | 66.67% |
| C1 Macro-F1 | 58.15% | 57.59% |
| C13 准确率 | 56.67% | 58.33% |
| C2–C11 Micro-F1 | 46.09% | 42.08% |
| 误导召回 | 12.5% | 0% |
| 可信→谣言误判 | 2 | 1 |
| 模型知识使用率 | — | 61.29% |
| 未解决 claim | — | 18.28% |

### phase2b（40 条，策略修复后冻结，仅一次）

| 指标 | legacy + LLM | claims + LLM |
|---|---:|---:|
| C1 准确率 | 75.00% | 65.00% |
| C1 Macro-F1 | 69.91% | 56.92% |
| C13 准确率 | 57.50% | 55.00% |
| C2–C11 Micro-F1 | 45.29% | 38.64% |
| 误导召回 | 0% | 0% |
| 可信→谣言误判 | 1 | 1 |
| 模型知识使用率 | — | 35.19% |
| 未解决 claim | — | 16.67% |

结论：

- claim 管线在离线/无 LLM 场景下可复现 legacy 的 C1，但**真实 LLM 下没有超过 legacy+LLM**；
- 误导召回仍为 0，可信/非健康误判未清零；
- C2–C11 默认不合并 LLM 标签，因此低于 legacy+LLM 的合并结果；
- 不应为了 phase2/2b 继续调参；若继续迭代，应新建 phase2c，并优先引入外部搜索/事实核查证据，而不是继续强化规则。

## 6. 后续扩展点

- `EvidenceProvider` 协议已预留：实现 `search` Provider 并注册 `HRG_EVIDENCE_PROVIDERS=local_kb,search` 即可接入外部搜索/事实核查；外部证据需 `authority=external`、真实 URL、`citation=true`，并增加独立优先级层。
- 更现实的下一步是：外部权威来源优先 + LLM 核验 + 本地 KB 兜底，而不是让模型内部知识承担证据。
- 所有 claim/evidence 仍保持请求级，不持久化用户文本。
