# 知识卡批次目录

`batches/*.jsonl` 是待导入的候选批次，不会被 `KnowledgeBase` 直接加载。通过
`scripts/import_facts.py` 校验后才会追加到 `data/knowledge/facts.jsonl`。

## ID 分配

| 批次 | 文件 | ID 范围 | 数量 | 累计 active |
|---|---|---|---:|---:|
| 1 | `batch_01.jsonl` | F031–F080 | 50 | 80 |
| 2 | `batch_02.jsonl` | F081–F140 | 60 | 140 |
| 3 | `batch_03.jsonl` | F141–F200 | 60 | 200 |

ID 一旦分配不得重编号或复用；过时卡保留 ID，改为 `status: "retired"` 并填写
`replaced_by`。

## 卡片模板

```json
{
  "id": "F031",
  "title": "一句话说明这张卡要纠正的误区",
  "topic": ["药品"],
  "health_topics": ["心脑血管"],
  "keywords": ["关键词1", "关键词2", "关键词3", "关键词4", "关键词5"],
  "aliases": ["口语说法1", "口语说法2"],
  "misinfo_patterns": ["对象.{0,10}(断言1|断言2)"],
  "support_patterns": ["对象.{0,12}(不能|不会|并非).{0,8}断言"],
  "misinfo_examples": ["一句会命中 misinfo_patterns 的谣言样例"],
  "support_examples": ["一句会命中 support_patterns 的正确表述"],
  "fact": "1–3 句事实结论，直接由来源支持。",
  "explanation": "为什么、依据是什么，点明常见误区的细微差别。",
  "sources": [
    {
      "org": "国家卫生健康委",
      "title": "《指南或规范名称》",
      "url": "http://www.nhc.gov.cn/",
      "year": "2024",
      "source_type": "guideline",
      "accessed": "2026-12-08"
    }
  ],
  "risk_tags": ["延误诊疗停药恶化"],
  "updated": "2026-12",
  "status": "active",
  "card_version": 1,
  "reviewed_at": "2026-12-08"
}
```

## 编写与导入检查清单

1. 先搜现有 `title/fact` 和模式，确认没有重复主张；一个主张只保留一张 canonical 卡。
2. `topic` 只能填 C11 行业标签；`health_topics` 首项是主主题，最多 2 项。
3. `misinfo_patterns` 必须包含“对象 + 断言”，不要写裸“致癌/排毒/有毒”；
   先跑 `python scripts/kb_report.py` 和 guard 语料。
4. `misinfo_examples` / `support_examples` 各 1–3 条，必须能触发本卡对应模式。
5. 来源至少 1 个，优先 2 个；新卡必须含一个 `guideline/standard/factsheet/systematic_review`
   且带 `accessed`。不编造标题、年份或深链；无法核验深链时用机构官网。
6. 导入前：

```bash
python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80 --dry-run
python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80
python scripts/validate_data.py
python scripts/kb_report.py --min-active 80
```

7. 每批必须配套 15 条 `data/eval/batch_XX_regression.jsonl`，并通过：
   - 旧 eval_set C1 37/37、Hit@1 32/32 不回退；
   - 本批回归 C1 ≥90%、pinned Hit@1 ≥85%；
   - guard 语料与可信/非健康样例零谣言模式误命中。
