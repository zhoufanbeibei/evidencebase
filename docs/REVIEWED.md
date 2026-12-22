# 人工审核后的开发集与保留集评估

## 审核记录

用户在对话中确认读完 160 题并采纳全部初审意见。Excel 的人工列仍为待审，未替用户填写。下列具体改写由助手执行，未经过第二轮人工逐字确认。未发布本地审核文件、个人库或密钥。

[开发集 v2](../data/eval/engineering_dev_v2.jsonl) 原样保留。[v3](../data/eval/engineering_dev_v3.jsonl) 保留 119 题，27 道并列题各拆为 a、b 两道单来源题，另 14 题保留编号并修订。共 167 正例和 20 负例。每个子题可按去掉后缀的编号回溯。主来源、块 ID 和原文短语保持配对，facts 单独表达评分同义词。eng062 调整了配对顺序；eng093 明确配置段；eng174 的片段只支持解释插件移除，故删去缺少证据的修复要求。

评估使用原 207 文档、2801 块的工程索引副本。v3 和[保留集](../data/eval/engineering_test.jsonl)共用知识库，标注来源含备选互斥。开发集双来源题从 56 道变为 29 道，不能跨版本直接相减。先复跑开发集，再写入[冻结配置](../experiments/release/reviewed_freeze.json)，随后评估保留集。运行时检索和生成代码沿用 984d05c。Adaptive 用于观察重排开销与证据覆盖的权衡，未更改产品默认策略。

## 同题检索结果

每题 Top-5，融合常数 60，重排候选 10。Hit 至少一个来源命中，Recall 为每题标注来源召回率的均值。表中 Token 只计重排。

| 正例 | 方案 | Hit@5 | Recall@5 | 找齐 | MRR | nDCG@5 | 重排调用 | Token |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 开发 | [原问重排](../experiments/ranking/dev_original.json) | 92.22% | 88.02% | 140/167 | 0.8822 | 0.8590 | 167 | 514749 |
| 开发 | [拆分重排](../experiments/ranking/dev_decompose.json) | 93.41% | 90.42% | 146/167 | 0.8802 | 0.8719 | 167 | 509856 |
| 开发 | [Adaptive](../experiments/ranking/dev_adaptive.json) | 93.41% | 90.42% | 146/167 | 0.8177 | 0.8257 | 26 | 82690 |
| 保留 | [原问重排](../experiments/ranking/test_original.json) | 97.14% | 85.71% | 26/35 | 0.9071 | 0.8409 | 35 | 112203 |
| 保留 | [拆分重排](../experiments/ranking/test_decompose.json) | 97.14% | 92.86% | 31/35 | 0.9143 | 0.8856 | 35 | 109546 |
| 保留 | [Adaptive](../experiments/ranking/test_adaptive.json) | 97.14% | 92.86% | 31/35 | 0.8833 | 0.8633 | 11 | 34832 |

只取未改动的 99 道开发正例，原问重排与拆分重排来源 Recall@5 为 88.38% 和 92.42%。保留集 14 道双来源题中，eng006、007、008、009、016 从命中一个变为找齐两个。保留集很小，这五题贡献了全部召回增量。Adaptive 与全量拆分相比，重排 Token 在开发集下降 83.78%，在保留集下降 68.20%。不要把它换算为总成本或响应速度。

## 40 题答案检查

[逐题回答与用量](../experiments/answer_eval/holdout_answers.json) 使用 qwen4-max、4096 字节上下文。正例复用冻结 Adaptive 实测排名并调用生成模型，负例走完整在线问答。共输入 44387、输出 23333 Token。

- 正例逐题短语覆盖均值为 80%，24/35 命中全部标注短语。规则受英文短语、同义表达和否定语义影响，不能解释成答案准确率。
- 35 题均至少解析到一条上下文内引用。原规则在 5 题报出 6 个越界项。逐项检查发现 eng008、011、015 是依赖名中的方括号，eng028 是两个 INI 配置段，eng030 是数组下标。保留原检测结果。ID 属于上下文也不证明陈述忠实。
- 5/5 负例和 4/35 正例的前 120 字检出拒答措辞。eng007、012、013、017 需区分部分拒答和整题误拒。负例只覆盖缺失的私有信息。
- 额外诊断显示，Adaptive 找回了 49 个指定块中的 36 个，24/35 题找齐指定块，其中 20 题也命中全部答案短语。eng007 的两篇文档均命中，但没有命中两个标注块，检索文本中缺少 OpenID，模型拒答第一问。具体块可能有等价替代，诊断数字仅用于定位问题。

## 验收与复现

在工作台的实验对照中切换到审核开发集 v3 或保留测试集。基线选 original · Rerank，对照选 Adaptive，筛选召回提升。保留集应显示五题。耗时与用量固定对照拆分全量重排。

离线执行 `python scripts/check_release.py` 和 `python -m pytest -q`。若需付费重放，使用相同工程语料、独立且无人占用的 Milvus Lite 索引和新的输出目录。以下示例使用本机原有副本。三条均成功后再对比结果。

```powershell
python scripts/evaluate_reviewed.py dev data/index/route31.db data/index/recheck
python scripts/evaluate_reviewed.py test data/index/route31.db data/index/recheck
python scripts/replay_holdout.py data/index/route31.db data/index/recheck
```

保留集已揭晓，后续作为回归集。下一轮先在开发集验证代码块引用解析和精确证据召回，再准备新盲测样本。

## 简历备选

在 207 篇工程文档上建立检索评测流程，基于人工审核修订开发集。在 35 道保留正例上，问题拆分与候选轮流分配将来源 Recall@5 从 85.71% 提升至 92.86%。引入自适应路由后保持该召回率，重排调用由 35 次降至 11 次，重排 Token 减少 68.20%，MRR 从 0.9143 降至 0.8833。