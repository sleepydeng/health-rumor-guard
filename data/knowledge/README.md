# 知识卡 schema

`facts.jsonl` 每行一张事实卡，是 RAG 检索、引用与辟谣科普卡的唯一生产数据源。
第一阶段已扩展到 **200 张 active 卡**；候选批次先放在 `batches/`，通过
`scripts/import_facts.py` 校验后才写入生产库。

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

## 字段说明

| 字段 | 说明 |
|---|---|
| `id` | 唯一编号 `F001`–`F200`；评测集 `evidence_fact` 会引用，不可重编号 |
| `title` | 知识卡标题，用于检索与引用 |
| `topic` | C11 行业标签（药品/保健食品/普通食品/医疗服务/医疗器械/美容抗衰/其他），可多选 |
| `health_topics` | 健康主题受控词表，1–2 项，首项为主主题；定义见 `health_topics.json` |
| `keywords` | 检索关键词（BM25 权重 2 倍） |
| `aliases` | 口语/同义词，进入 BM25（权重 2 倍）；不得与 keywords 重复 |
| `misinfo_patterns` | 谣言模式（Python 正则）；命中后倾向判“谣言” |
| `support_patterns` | 支持/辟谣模式；命中后倾向判“可信” |
| `misinfo_examples` | 1–3 条会触发本卡谣言模式的样例；新卡必填 |
| `support_examples` | 1–3 条会触发本卡支持模式的样例；新卡必填 |
| `fact` | 事实结论（用于科普卡“事实核查”） |
| `explanation` | 原因/证据解释（用于科普卡“为什么”） |
| `sources` | 官方来源列表；新卡至少一个 `guideline/standard/factsheet/systematic_review` 来源并带 `accessed` |
| `risk_tags` | 风险提示标签（仅作展示/审计，当前不直接注入风险分） |
| `updated` | 最近复核年月 `YYYY-MM` |
| `status` | `active / draft / retired`；只有 active 会被 `KnowledgeBase` 加载 |
| `card_version` | 卡片内容版本，实质性修改时递增 |
| `reviewed_at` | 最近复核日期 `YYYY-MM-DD`；active 卡必填 |
| `replaced_by` | retired 卡指向替代卡 ID |

`sources[].source_type` 取值：`guideline / standard / factsheet / official_website / systematic_review / textbook`。

## 编写规范

1. **事实结论必须可被权威来源支持**；没有把握的写“存疑”，不要编造。
2. `misinfo_patterns` 必须包含“对象 + 断言”，避免裸“致癌/排毒/有毒”；优先使用
   `.{0,N}` 限制跨度，必要时使用 `(?<!不)` 等负向断言。
3. `support_patterns` 用于识别正规科普，避免把“疫苗不会导致自闭症”判成谣言。
4. 来源优先使用国家部委、学会、WHO、Cochrane 等官网/指南；新卡不编造标题、年份或深链，
   无法核验深链时用机构官网并填写 `accessed`。
5. 一个主张只保留一张 canonical 卡；重叠时保留旧卡，新卡用 `retired + replaced_by`。
6. 新卡必须提供 `misinfo_examples` / `support_examples`，且能触发本卡对应模式。

## 批次与校验

```bash
# 1) 在 batches/batch_XX.jsonl 编写候选卡；模板见 batches/README.md
# 2) 干跑校验（ID 范围、schema、重复、guard、可信样例误命中）
python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80 --dry-run
# 3) 正式追加到 facts.jsonl
python scripts/import_facts.py --batch data/knowledge/batches/batch_01.jsonl --expect-range 31-80
# 4) 全量校验与回归
python scripts/validate_data.py
python scripts/kb_report.py --min-active 200
python -m unittest discover -s tests -v
python scripts/evaluate.py --no-llm
```

`guard_cases.jsonl` 是 32 条负向/语境样例（提问、否定、辟谣、可信表述、碰撞陷阱）。
`validate_data.py` 会要求这些样例零谣言模式命中，并要求所有金标准为“可信/非健康”的
评测样例零谣言模式命中。

## 复核与状态

- `active` 卡必须有 `reviewed_at`；超过 18 个月未更新会在 `kb_report.py` 中标记。
- `retired` 卡保留 ID，不删除，填写 `replaced_by`，避免打断评测引用。
- 修改 `facts.jsonl` 后需要重启 Web 服务；`/api/health` 会暴露 `knowledge_version`
  （KB fingerprint）帮助确认加载版本。
