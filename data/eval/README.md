# 评测集说明

| 文件 | 用途 | 是否参与调参 | 说明 |
|---|---|---|---|
| `eval_set.jsonl` | 回归集（37 条） | 是 | 规则开发过程中反复使用，100% 指标**不代表泛化能力** |
| `heldout_set.jsonl` | 首轮留出集（18 条） | 首轮否，后转为开发集 | 首轮 C1 准确率 38.89%，暴露健康词典覆盖不足；修复后 83.33% |
| `test_set.jsonl` | 冒烟测试集（12 条） | 是（小样本） | 覆盖典型场景，用于演示与回归，不是独立基准 |

## 复现

```bash
# 回归集
python scripts/evaluate.py --no-llm

# 冒烟测试集
python scripts/evaluate.py --eval data/eval/test_set.jsonl --out outputs/test_report --no-llm

# 首轮留出集（注意：当前规则已在其上做过修复，结果不再是无偏留出）
python scripts/evaluate.py --eval data/eval/heldout_set.jsonl --out outputs/heldout_check --no-llm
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
