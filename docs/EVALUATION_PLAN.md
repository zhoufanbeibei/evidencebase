# EvidenceBase 评估计划

> 历史基线中的 Recall@5 对应来源 Hit@5。新版来源 Recall@5 及实测进度见[交付记录](DELIVERY.md)。

## 1. 问题类型

评估集至少包含以下类型：

- `single_hop`：一个文本块即可回答
- `multi_hop`：需要组合多个文本块
- `comparison`：比较两个框架、版本或方案
- `version_sensitive`：答案依赖版本或发布日期
- `unanswerable`：知识库中没有足够证据
- `keyword_exact`：包含 API、函数名、版本号或配置项

## 2. 问题格式

```json
{
  "id": "q001",
  "question": "问题文本",
  "question_type": "single_hop",
  "expected_source_ids": ["document-001"],
  "answer_points": ["标准答案必须包含的事实"],
  "must_cite": true
}
```

## 3. 检索指标

- Recall@K
- MRR
- nDCG
- 期望来源命中率
- 多跳问题的证据覆盖率
- 无答案问题的拒答准确率

## 4. 生成指标

- 上下文相关性
- 答案事实一致性
- 引用准确率
- 答案完整性
- 无答案时的拒答质量

Ragas 用于辅助评估，人工审核的问题集作为主要对照。自动生成的问题需要抽样检查后才能加入正式评估集。

## 5. 工程指标

- p50 延迟
- p95 延迟
- 单次请求 Token 消耗
- 单次请求成本
- 文档首次建库时间
- 单文档增量更新时间
- 删除文档后的清理时间

## 6. 对照实验

至少保存以下实验：

```text
E0 纯向量检索
E1 向量检索 + BM25
E2 混合检索 + RRF
E3 混合检索 + Reranker
E4 混合检索 + Graph RAG
E5 查询改写 + 混合检索 + Graph RAG
```

每次实验必须保存分块参数、Top-K、融合权重、模型、运行时间和结果文件。

## 7. 首轮结果

使用 30 个问题、Top-K=5 和 RRF-K=60：

```text
Dense Recall@5：0.9667
Hybrid Recall@5：1.0000
```

混合检索额外命中 `q003`。它的 Dense Top-5 没有命中 `rag-quickstart`，关键词检索将 `rag-quickstart-0004` 加入候选，RRF 融合后命中标准来源。完整记录保存在 `experiments/baseline/retrieval_report.json`。

## 8. Reranker 优化结果

使用 Hybrid Top-10 作为候选，调用 Qwen `qwen3-rerank` 排序后取 Top-5：

```text
Dense Recall@5：0.9667
Hybrid Recall@5：1.0000
Hybrid + Reranker Recall@5：1.0000
Reranker 平均延迟：353.42 ms
Reranker p95 延迟：382.97 ms
```

Reranker 保持了 Hybrid 的召回结果，并为候选文本提供了二次相关性分数。完整记录保存在 `experiments/reranker/retrieval_report.json`。

## 9. 统一问答入口回归

本阶段将 Dense、Hybrid 和 Hybrid + Reranker 接入同一个 `ask` 命令，问答上下文、引用格式和生成模型保持一致。检索算法和评估问题集没有改变，因此本阶段用同一组 30 个问题做回归：

```text
Dense Recall@5：0.9667
Hybrid Recall@5：1.0000
Hybrid + Reranker Recall@5：1.0000
Reranker 平均延迟：336.49 ms
Reranker p95 延迟：359.33 ms
```

回归报告保存在 `experiments/strategy_interface/retrieval_report.json`。Reranker 延迟会随 API 网络状况变化，召回指标用于与后续查询改写实验对照。

## 10. 查询改写对照结果

使用同一组 30 个问题、Top-K=5 和 RRF-K=60：

| 配置 | Dense Recall@5 | Hybrid Recall@5 | Rerank Recall@5 | 平均改写耗时 |
| --- | ---: | ---: | ---: | ---: |
| Original | 0.9667 | 1.0000 | 未启用 | 0 ms |
| Step-back | 0.9667 | 1.0000 | 未启用 | 1330.11 ms |
| Multi-query | 1.0000 | 1.0000 | 未启用 | 1855.72 ms |
| Multi-query + Reranker | 1.0000 | 1.0000 | 1.0000 | 2358.84 ms |

Multi-query 的 Dense 召回额外命中原始 Dense 漏掉的问题。它平均生成三个查询，改写请求会增加模型调用延迟。完整报告保存在 `experiments/query_rewriting/` 下的对应目录。

## 11. 答案级评估结果

使用同一组 30 个问题、Top-K=5 和相同的 Qwen 裁判提示：

| 配置 | 相关性 | 事实一致性 | 完整性 | 引用准确性 | 引用存在率 | 引用合法率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid + Original | 4.97 | 4.83 | 4.63 | 5.00 | 1.0000 | 1.0000 |
| Multi-query + Reranker | 4.93 | 4.90 | 4.63 | 4.73 | 0.9667 | 0.9611 |

两组评估的 Qwen 裁判 JSON 都是 30/30 条解析成功。规则答案点覆盖率受评估集中的抽象要点影响，原始 Hybrid 为 0.2778，Multi-query + Reranker 为 0.3194，因此当前阶段将它作为辅助指标。完整报告保存在 `experiments/answer_eval/`。

## 12. 增量更新验收

增量同步使用状态文件记录文档 SHA-256、分块参数和 chunk ID。临时 Milvus Lite 库的验证结果如下：

```text
首次同步：新增 2 个文档，upsert 2 个 chunk
第二次同步：新增 1 个文档，修改 1 个文档，删除 1 个文档
第二次同步：upsert 2 个 chunk，删除 1 个旧 chunk
重复同步：没有新增、修改或删除，upsert 0 个 chunk
```

状态文件保存在 `data/index/index_state.json`，当前知识库记录 12 个文档和 177 个 chunk，索引版本为 1。

## 13. Graph RAG 基线

本阶段使用 Qwen 按文档抽取实体和关系，使用 SQLite 保存图结构和 chunk 证据。最近一次图谱包含 12 个文档、177 个 chunk、745 个实体和 573 条关系。由于实体边界由模型抽取，重建图谱时统计可能有轻微变化。

同一组 30 个问题、Top-K=5 的结果如下：

```text
纯图检索 Recall@5：0.7000（重复运行范围为 0.7000～0.8333）
Graph + Hybrid RRF Recall@5：1.0000
Graph 策略答案点覆盖率：0.3083
Graph 策略引用存在率：0.9667
Graph 策略引用合法率：0.9667
```

纯图结果用于观察实体规划和关系证据的独立效果。生产式 Graph RAG 入口使用 Graph + Hybrid 融合，避免实体抽取漏检直接损失原有召回。完整报告保存在 `experiments/graph_rag/` 和 `experiments/answer_eval/graph/`。

## 14. Graph RAG 优化结果

本阶段加入实体别名、一跳关系证据扩展和文档哈希缓存。缓存验收显示，第一次构建抽取 12 份文档，第二次构建缓存命中 12 份文档，抽取次数为 0。

```text
纯图检索 Recall@5：0.8667
Graph + Hybrid RRF Recall@5：1.0000
答案点覆盖率：0.2889
引用存在率：1.0000
引用合法率：1.0000
```
