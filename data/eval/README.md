# 评测集说明

| 文件 | 用途 | 是否参与调参 | 说明 |
|---|---|---|---|
| `eval_set.jsonl` | 回归集（37 条） | 是 | 规则开发过程中反复使用，100% 指标**不代表泛化能力** |
| `heldout_set.jsonl` | 首轮留出集（18 条） | 首轮否，后转为开发集 | 首轮 C1 准确率 38.89%，暴露健康词典覆盖不足；修复后 83.33% |
| `test_set.jsonl` | 冒烟测试集（12 条） | 是（小样本） | 覆盖典型场景，用于演示与回归，不是独立基准 |
| `phase1_heldout.jsonl` | 扩容盲测集（40 条） | 否 | 2026-12-08 在扩容前冻结，覆盖 18 个健康主题；最终验收只运行一次 |
| `batch_01_regression.jsonl` | 第一批回归（15 条） | 是 | F031–F080 新增卡配套；C1 100%、Hit@1 100% |
| `batch_02_regression.jsonl` | 第二批回归（15 条） | 是 | F081–F140 新增卡配套；C1 100%、Hit@1 100% |
| `batch_03_regression.jsonl` | 第三批回归（15 条） | 是 | F141–F200 新增卡配套；C1 100%、Hit@1 100% |

`phase1_heldout.jsonl` 的冻结 SHA-256（2026-12-08，扩容完成后补齐 `evidence_fact` 后的最终版本）：

```text
5035625c185b61a55ec934e2b7f4e81eea2db13b9263dd96b4ba5795831ca993
```

> 该集合在 200 张知识卡建设完成前生成，开发期间没有运行过分析器，也没有据此调参；扩容完成后仅按编写笔记机械补齐 26 条 `evidence_fact`，随后运行一次。若因安全关键问题修改规则，必须在报告中声明该盲测已被污染。

## 主张-证据管线盲测集（phase2）

`phase2_heldout.jsonl` 在实现主张-证据管线之前创建并冻结，共 60 条：

- 24 谣言、8 误导、12 可信、8 存疑、8 非健康；
- 47 条带 `evidence_fact`，20 条带 `gold.claims`（1–3 条 claim 级金标准）；
- 与旧评测、phase1、三批回归做字符 n-gram 去重，无 Jaccard > 0.85 的重叠。

冻结 SHA-256：

```text
da9397ee27ca72f3c2e8b4d1f692914eb44a7ee94507eb67404677ef9b6dcfd4
```

> phase2 只在主张-证据管线实现完成后运行一次。开发期间不得用它调参；如果因其结果修改代码，必须新建 `phase2b_heldout.jsonl` 并声明污染。phase1 从此只作回归集，不再作为干净的架构对比盲测。

## 主张-证据管线第二轮盲测集（phase2b）

`phase2b_heldout.jsonl` 在 phase2 结果用于诊断、策略调整之后创建，共 40 条：

- 16 谣言、6 误导、8 可信、5 存疑、5 非健康；
- 30 条带 `evidence_fact`，13 条带 `gold.claims`；
- 与 phase2、phase1、旧评测和三批回归无 Jaccard > 0.85 的重叠。

冻结 SHA-256：

```text
9f54dbd6bf4129cdd3197cc980a399e68b318edada705c1c7faf41aaaa0131a8
```

> phase2b 只在第二轮修复完成后运行一次。若仍未达标且继续改代码，必须再创建新的盲测集，不能把 phase2b 当作可反复调参的开发集。

## 主张-证据管线盲测结果

| 指标 | phase2 legacy+LLM | phase2 claims+LLM | phase2b legacy+LLM | phase2b claims+LLM |
|---|---:|---:|---:|---:|
| C1 准确率 | 68.33% | 66.67% | 75.00% | 65.00% |
| C1 Macro-F1 | 58.15% | 57.59% | 69.91% | 56.92% |
| C13 准确率 | 56.67% | 58.33% | 57.50% | 55.00% |
| C2–C11 Micro-F1 | 46.09% | 42.08% | 45.29% | 38.64% |
| 可信→谣言误判 | 2 | 1 | 1 | 1 |
| 非健康→谣言误判 | 0 | 0 | 0 | 0 |
| 模型知识使用率 | — | 61.29% | — | 35.19% |
| 未解决 claim | — | 18.28% | — | 16.67% |

结论：claim 管线未超过 `legacy+LLM`，且未达到预注册门禁；因此 `HRG_CLAIM_MODE` 默认改为 `off`。phase2/phase2b 仅用于诊断，不再用于调参；后续如继续迭代，应新建 phase2c，并优先接入外部搜索/事实核查 Provider。详见 [docs/claim_pipeline.md](../../docs/claim_pipeline.md)。

## 扩容盲测结果（200 张卡，`--no-llm`）

| 指标 | 结果 |
|---|---:|
| C1 准确率 | 47.50% |
| C1 Macro-F1 | 42.22% |
| C2–C11 Micro-F1 | 64.35% |
| C13 准确率 | 57.50% |
| Hit@1（26 条有金标准证据卡） | 61.54% |
| Hit@3 | 80.77% |
| Hit@5 | 88.46% |

结果未用于回改规则。它说明：检索通常能找到相关卡，但正则模式对换了说法的文本命中不足；下一阶段应优先做同义表达扩增、语义检索/LLM 复核，而不是继续单纯加卡。

## 复现

```bash
# 回归集
python scripts/evaluate.py --no-llm

# 冒烟测试集
python scripts/evaluate.py --eval data/eval/test_set.jsonl --out outputs/test_report --no-llm

# 首轮留出集（注意：当前规则已在其上做过修复，结果不再是无偏留出）
python scripts/evaluate.py --eval data/eval/heldout_set.jsonl --out outputs/heldout_check --no-llm

# 三批扩容回归
python scripts/evaluate.py --eval data/eval/batch_01_regression.jsonl --out outputs/batch01_report --no-llm
python scripts/evaluate.py --eval data/eval/batch_02_regression.jsonl --out outputs/batch02_report --no-llm
python scripts/evaluate.py --eval data/eval/batch_03_regression.jsonl --out outputs/batch03_report --no-llm

# 扩容盲测（只应在最终验收运行；开发期间不要运行）
python scripts/evaluate.py --eval data/eval/phase1_heldout.jsonl --out outputs/phase1_heldout_report --no-llm
```

## 金标准格式

```json
{
  "id": "E01",
  "text": "……",
  "meta": {"platform": "微信群", "account_count": 5},
  "gold": {
    "verdict": "谣言",
    "dimensions": {"C2": ["夸大功效"], "C9": ["慢性病患者"], "C10": ["延误诊疗停药恶化"]},
    "risk_level": "重大",
    "evidence_fact": "F002"
  }
}
```

- `dimensions` 只列正标签；
- `risk_level` 使用 C13 四级；
- `evidence_fact` 可选，用于检索 Hit@K；
- 新增评测集后用 `python scripts/validate_data.py` 校验。

## 诚实声明

这些集合都是**内部小样本**，不是随机抽样、不是多中心标注、也不是官方基准。规则在回归集与冒烟集上迭代过，因此 100% 的 C1/C13 准确率只能说明“回归通过”，不能说明真实线上效果。项目在 README 中保留了首轮留出集 38.89% 的失败记录，用于提醒后续必须做数据扩增、向量召回、LLM 复核与人工在环。
