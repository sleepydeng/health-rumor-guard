# 知识卡 schema

`facts.jsonl` 每行一张事实卡，是 RAG 检索、引用与辟谣科普卡的唯一数据源。

```json
{
  "id": "F001",
  "title": "保健食品不能替代药物治疗疾病",
  "topic": ["保健食品"],
  "keywords": ["保健品", "保健食品", "替代药物"],
  "misinfo_patterns": ["保健品.{0,8}(?<!不)能.{0,4}(治好|治愈|根治|治疗)"],
  "support_patterns": ["保健食品.{0,12}(不是|不能).{0,8}(药物|药|替代)"],
  "fact": "一句话事实结论",
  "explanation": "为什么、依据是什么",
  "sources": [
    {"org": "国家市场监督管理总局", "title": "《保健食品标注警示用语指南》", "url": "https://www.samr.gov.cn/", "year": "2019"}
  ],
  "risk_tags": ["延误诊疗停药恶化", "群众财产损失"],
  "updated": "2025-01"
}
```

## 字段说明

| 字段 | 说明 |
|---|---|
| `id` | 唯一编号，评测集 `evidence_fact` 会引用 |
| `title` | 知识卡标题，用于检索与引用 |
| `topic` | C11 行业标签，可多选 |
| `keywords` | 检索关键词（会加权） |
| `misinfo_patterns` | 谣言模式（Python 正则）；命中后倾向判“谣言” |
| `support_patterns` | 支持/辟谣模式；命中后倾向判“可信” |
| `fact` | 事实结论（用于科普卡“事实核查”） |
| `explanation` | 原因/证据解释（用于科普卡“为什么”） |
| `sources` | 官方来源列表 |
| `risk_tags` | 风险提示标签（仅作展示/审计，当前不直接注入风险分） |
| `updated` | 最近复核年月 |

## 编写规范

1. **事实结论必须可被权威来源支持**；没有把握的写“存疑”，不要编造。
2. `misinfo_patterns` 要尽量具体，避免把正规科普中的否定表述误伤；必要时使用 `(?<!不)` 等负向断言。
3. `support_patterns` 用于识别正规科普，避免把“疫苗不会导致自闭症”判成谣言。
4. 来源优先使用国家部委、学会、WHO、Cochrane 等官网/指南；链接可用机构官网。
5. 新增/修改后运行：

```bash
python scripts/validate_data.py
python -m unittest discover -s tests -v
python scripts/evaluate.py --no-llm
```

## 注意

`facts.jsonl` 是当前唯一数据源；新增/修改知识卡请直接编辑本文件，并运行 `python scripts/validate_data.py` 校验。
