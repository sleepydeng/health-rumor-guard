# 知识库扩容说明（30 → 200）

## 目标与结果

第一阶段将 `data/knowledge/facts.jsonl` 从 30 张初始卡扩展到 **200 张 active 卡**，
分三批建设，18 个健康主题全部达到目标：

| 批次 | 文件 | ID 范围 | 新增 | 累计 |
|---|---|---|---:|---:|
| 初始 MVP | `facts.jsonl` | F001–F030 | 30 | 30 |
| Batch 1 | `batches/batch_01.jsonl` | F031–F080 | 50 | 80 |
| Batch 2 | `batches/batch_02.jsonl` | F081–F140 | 60 | 140 |
| Batch 3 | `batches/batch_03.jsonl` | F141–F200 | 60 | 200 |

主题配额与当前数量见 `data/knowledge/health_topics.json` 和
`docs/reports/kb_report.md`。

## 每批工作流

1. 在 `data/knowledge/batches/batch_XX.jsonl` 按模板编写候选卡（模板见
   `data/knowledge/batches/README.md`）。
2. `python scripts/import_facts.py --batch ... --expect-range ... --dry-run`
   做 schema、ID 范围、重复、示例、guard 语料与可信样例误命中检查。
3. 正式导入后运行：
   ```bash
   python scripts/validate_data.py
   python scripts/kb_report.py --min-active 80   # 每批调整
   python -m unittest discover -s tests -v
   python scripts/evaluate.py --no-llm
   python scripts/evaluate.py --eval data/eval/batch_0X_regression.jsonl --out outputs/batch0X_report --no-llm
   ```
4. 每批配套 15 条回归样例；旧 `eval_set` 37/37、Hit@1 32/32 不得回退。

## 卡片质量规则

- 一卡一主张；不删除旧卡，过时卡用 `status: retired` + `replaced_by`。
- `misinfo_patterns` 必须含“对象 + 断言”，禁止裸“致癌/排毒/有毒”。
- 新卡必须有 `misinfo_examples` / `support_examples`，且能触发本卡模式。
- 来源至少 1 个权威指南/标准/事实清单/系统综述，带 `accessed`；不编造标题、年份或深链。
- 新卡 `health_topics` 1–2 项；`topic` 只填 C11；`risk_tags` 只填 C10。
- 所有 active 卡必须有 `reviewed_at`；超过 18 个月未更新会在报告中标记。

## 扩容后的真实结果

- 旧回归集：C1 37/37、C13 37/37、Hit@1 32/32，未回退。
- 三批新增回归集：C1 均为 100%，Hit@1 均为 100%。
- 200 张卡、18 个主题目标全部达标，guard 语料与可信/非健康样例零谣言模式误命中。
- **扩容盲测集**（40 条，建设前冻结、未参与调参）：C1 47.50%，Macro-F1 42.22%，
  C2–C11 Micro-F1 64.35%，C13 57.50%，Hit@1 61.54%，Hit@3 80.77%。

盲测结果说明：卡片数量和主题覆盖已经补上，但正则模式对同义改写、口语化表达仍然
脆弱；下一阶段应优先做模式/同义表达扩增、语义检索或 LLM 复核，而不是继续单纯
增加卡片数量。该盲测结果未用于回改规则，以避免污染。
