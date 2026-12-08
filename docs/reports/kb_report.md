# 知识库覆盖率与质量报告

- 文件：`C:\Users\dengc\Desktop\hrd\health-rumor-guard\data\knowledge\facts.jsonl`
- KB fingerprint：`92fb887d3db3`
- 总卡数：**200**（active **200** / draft 0 / retired 0）

## 1. 健康主题覆盖

| 主题 | 当前 | 目标 | 缺口 |
|---|---:|---:|---:|
| 心脑血管 | 18 | 18 | — |
| 内分泌与代谢 | 15 | 15 | — |
| 肿瘤防治 | 14 | 14 | — |
| 呼吸系统与感染 | 10 | 10 | — |
| 消化系统与肝胆 | 12 | 12 | — |
| 肾与泌尿 | 7 | 7 | — |
| 妇产与生殖健康 | 8 | 8 | — |
| 儿童与青少年健康 | 12 | 12 | — |
| 老年健康 | 7 | 7 | — |
| 营养与食品安全 | 17 | 17 | — |
| 保健食品与膳食补充剂 | 14 | 14 | — |
| 药品与用药安全 | 14 | 14 | — |
| 疫苗与公共卫生 | 9 | 9 | — |
| 中医养生与理疗 | 9 | 9 | — |
| 美容抗衰与皮肤 | 9 | 9 | — |
| 精神心理与睡眠 | 9 | 9 | — |
| 环境与职业健康 | 8 | 8 | — |
| 骨骼、口腔与五官 | 8 | 8 | — |

- 未标注健康主题的 active 卡：0 张
- 次主题分布：{'儿童与青少年健康': 1, '营养与食品安全': 1, '保健食品与膳食补充剂': 1}

## 2. C11 行业与风险标签

- C11：{'保健食品': 27, '药品': 62, '医疗服务': 65, '普通食品': 42, '医疗器械': 7, '其他': 8, '美容抗衰': 8}
- risk_tags：{'延误诊疗停药恶化': 135, '群众财产损失': 33, '公众恐慌': 20, '公共卫生秩序': 16, '侵害被冒用名人名誉信誉': 1}

## 3. 质量与复核

- 缺少 reviewed_at：0 张
- 超过 18 个月未更新：29 张（F001, F003, F004, F005, F006, F007, F008, F009, F010, F011）
- 来源类型：{'(未标注)': 61, 'guideline': 174, 'factsheet': 25, 'standard': 4}
- 缺少 source_type：30 张；缺少 accessed：30 张
- 高频来源域名：{'www.cma.org.cn': 86, 'www.cnsoc.org': 34, 'www.nhc.gov.cn': 27, 'www.nmpa.gov.cn': 26, 'www.chinacdc.cn': 24, 'www.chinacancer.org': 13, 'www.who.int': 10, 'www.natcm.gov.cn': 10, 'www.nccd.org.cn': 9, 'www.samr.gov.cn': 7}

## 4. 评测覆盖

| 文件 | 条数 |
|---|---:|
| batch_01_regression.jsonl | 15 |
| batch_02_regression.jsonl | 15 |
| batch_03_regression.jsonl | 15 |
| eval_set.jsonl | 37 |
| heldout_set.jsonl | 18 |
| phase1_heldout.jsonl | 40 |
| test_set.jsonl | 12 |

- 评测 verdict 分布：{'谣言': 94, '可信': 32, '存疑': 12, '非健康': 13, '误导': 1}
- 带 evidence_fact 的样本：97
- 按证据卡主主题覆盖：{'心脑血管': 16, '内分泌与代谢': 7, '肿瘤防治': 14, '消化系统与肝胆': 6, '药品与用药安全': 10, '疫苗与公共卫生': 5, '老年健康': 1, '环境与职业健康': 5, '妇产与生殖健康': 2, '营养与食品安全': 9, '骨骼、口腔与五官': 1, '儿童与青少年健康': 4, '保健食品与膳食补充剂': 7, '美容抗衰与皮肤': 4, '呼吸系统与感染': 3, '精神心理与睡眠': 1, '肾与泌尿': 1, '中医养生与理疗': 1}

## 5. 校验问题

- [warning] F001 旧卡来源缺少 source_type（迁移期允许）
- [warning] F001 旧卡来源缺少 accessed（迁移期允许）
- [warning] F002 旧卡来源缺少 source_type（迁移期允许）
- [warning] F002 旧卡来源缺少 accessed（迁移期允许）
- [warning] F003 旧卡来源缺少 source_type（迁移期允许）
- [warning] F003 旧卡来源缺少 accessed（迁移期允许）
- [warning] F004 旧卡来源缺少 source_type（迁移期允许）
- [warning] F004 旧卡来源缺少 accessed（迁移期允许）
- [warning] F005 旧卡来源缺少 source_type（迁移期允许）
- [warning] F005 旧卡来源缺少 accessed（迁移期允许）
- [warning] F006 旧卡来源缺少 source_type（迁移期允许）
- [warning] F006 旧卡来源缺少 accessed（迁移期允许）
- [warning] F006 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F007 旧卡来源缺少 source_type（迁移期允许）
- [warning] F007 旧卡来源缺少 accessed（迁移期允许）
- [warning] F007 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F008 旧卡来源缺少 source_type（迁移期允许）
- [warning] F008 旧卡来源缺少 accessed（迁移期允许）
- [warning] F009 旧卡来源缺少 source_type（迁移期允许）
- [warning] F009 旧卡来源缺少 accessed（迁移期允许）
- [warning] F009 与 F006 使用相同来源 URL：https://www.kepuchina.cn/
- [warning] F010 旧卡来源缺少 source_type（迁移期允许）
- [warning] F010 旧卡来源缺少 accessed（迁移期允许）
- [warning] F010 与 F009 使用相同来源 URL：https://www.who.int/zh/news-room/fact-sheets/detail/electromagnetic-fields
- [warning] F010 与 F008 使用相同来源 URL：https://www.chinacdc.cn/
- [warning] F011 旧卡来源缺少 source_type（迁移期允许）
- [warning] F011 旧卡来源缺少 accessed（迁移期允许）
- [warning] F011 与 F008 使用相同来源 URL：https://www.chinacdc.cn/
- [warning] F012 旧卡来源缺少 source_type（迁移期允许）
- [warning] F012 旧卡来源缺少 accessed（迁移期允许）
- [warning] F013 sources[2] 域名不在常用权威机构清单：www.uspreventiveservicestaskforce.org
- [warning] F013 旧卡来源缺少 source_type（迁移期允许）
- [warning] F013 旧卡来源缺少 accessed（迁移期允许）
- [warning] F013 与 F002 使用相同来源 URL：https://www.nccd.org.cn/
- [warning] F014 旧卡来源缺少 source_type（迁移期允许）
- [warning] F014 旧卡来源缺少 accessed（迁移期允许）
- [warning] F014 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F015 旧卡来源缺少 source_type（迁移期允许）
- [warning] F015 旧卡来源缺少 accessed（迁移期允许）
- [warning] F015 与 F014 使用相同来源 URL：https://ods.od.nih.gov/
- [warning] F015 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F016 旧卡来源缺少 source_type（迁移期允许）
- [warning] F016 旧卡来源缺少 accessed（迁移期允许）
- [warning] F016 与 F008 使用相同来源 URL：https://www.chinacdc.cn/
- [warning] F017 旧卡来源缺少 source_type（迁移期允许）
- [warning] F017 旧卡来源缺少 accessed（迁移期允许）
- [warning] F017 与 F006 使用相同来源 URL：https://www.kepuchina.cn/
- [warning] F017 与 F007 使用相同来源 URL：https://www.piyao.org.cn/
- [warning] F018 旧卡来源缺少 source_type（迁移期允许）
- [warning] F018 旧卡来源缺少 accessed（迁移期允许）
- [warning] F018 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F019 sources[1] 域名不在常用权威机构清单：www.cas.cn
- [warning] F019 旧卡来源缺少 source_type（迁移期允许）
- [warning] F019 旧卡来源缺少 accessed（迁移期允许）
- [warning] F019 与 F001 使用相同来源 URL：https://www.samr.gov.cn/
- [warning] F020 旧卡来源缺少 source_type（迁移期允许）
- [warning] F020 旧卡来源缺少 accessed（迁移期允许）
- [warning] F020 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F021 旧卡来源缺少 source_type（迁移期允许）
- [warning] F021 旧卡来源缺少 accessed（迁移期允许）
- [warning] F021 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F021 与 F007 使用相同来源 URL：https://www.piyao.org.cn/
- [warning] F022 旧卡来源缺少 source_type（迁移期允许）
- [warning] F022 旧卡来源缺少 accessed（迁移期允许）
- [warning] F022 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F023 旧卡来源缺少 source_type（迁移期允许）
- [warning] F023 旧卡来源缺少 accessed（迁移期允许）
- [warning] F023 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F024 旧卡来源缺少 source_type（迁移期允许）
- [warning] F024 旧卡来源缺少 accessed（迁移期允许）
- [warning] F024 与 F006 使用相同来源 URL：https://www.kepuchina.cn/
- [warning] F024 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F025 旧卡来源缺少 source_type（迁移期允许）
- [warning] F025 旧卡来源缺少 accessed（迁移期允许）
- [warning] F025 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F025 与 F008 使用相同来源 URL：https://www.chinacdc.cn/
- [warning] F026 sources[2] 域名不在常用权威机构清单：www.chinastroke.org.cn
- [warning] F026 旧卡来源缺少 source_type（迁移期允许）
- [warning] F026 旧卡来源缺少 accessed（迁移期允许）
- [warning] F026 与 F002 使用相同来源 URL：https://www.nccd.org.cn/
- [warning] F027 旧卡来源缺少 source_type（迁移期允许）
- [warning] F027 旧卡来源缺少 accessed（迁移期允许）
- [warning] F028 旧卡来源缺少 source_type（迁移期允许）
- [warning] F028 旧卡来源缺少 accessed（迁移期允许）
- [warning] F028 与 F001 使用相同来源 URL：https://www.samr.gov.cn/
- [warning] F028 与 F001 使用相同来源 URL：https://www.samr.gov.cn/
- [warning] F029 旧卡来源缺少 source_type（迁移期允许）
- [warning] F029 旧卡来源缺少 accessed（迁移期允许）
- [warning] F029 与 F020 使用相同来源 URL：https://www.cma.org.cn/
- [warning] F029 与 F004 使用相同来源 URL：http://www.chinacancer.org/
- [warning] F030 旧卡来源缺少 source_type（迁移期允许）
- [warning] F030 旧卡来源缺少 accessed（迁移期允许）
- [warning] F030 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F030 与 F005 使用相同来源 URL：https://www.cnsoc.org/
- [warning] F030 与 F007 使用相同来源 URL：https://www.piyao.org.cn/
- [warning] F031 与 F002 使用相同来源 URL：https://www.nccd.org.cn/
- [warning] F031 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- [warning] F032 与 F020 使用相同来源 URL：https://www.cma.org.cn/
- [warning] F032 与 F018 使用相同来源 URL：https://www.nmpa.gov.cn/
- [warning] F033 与 F012 使用相同来源 URL：http://www.nhc.gov.cn/
- ……其余 195 条省略

> 本报告由 `scripts/kb_report.py` 自动生成。