# EvidenceBase 下一阶段计划

> 历史基线中的 Recall@5 对应来源 Hit@5。新版来源 Recall@5 及实测进度见[交付记录](DELIVERY.md)。

当前阶段已经完成：

- Dense RAG
- BM25
- RRF 混合检索
- Qwen qwen3-rerank
- 30 题 Recall@5 对照

当前结果：

```text
Dense Recall@5：0.9667
Hybrid Recall@5：1.0000
Hybrid + Reranker Recall@5：1.0000
Reranker 平均延迟：353.42 ms
Reranker p95 延迟：382.97 ms
```

## 已完成的下一阶段一

统一问答检索策略：

```text
ask --strategy dense
ask --strategy hybrid
ask --strategy rerank
```

让不同检索策略都能进入同一套证据上下文、生成、引用和评估流程。

已完成内容：

- `ask --strategy dense`
- `ask --strategy hybrid`
- `ask --strategy rerank`
- 输出中记录 `retrieval_strategy` 和引用块 ID
- 30 题检索回归结果保持 Dense 0.9667、Hybrid 1.0000、Rerank 1.0000

## 已完成的下一阶段二

加入查询改写：

- 原始查询
- Multi-query
- Step-back 查询
- 查询路由
- 元数据过滤

每种策略都需要保存 Recall、延迟、Token 消耗和答案引用结果。

已完成内容：

- `--rewrite original`
- `--rewrite multi-query`
- `--rewrite step-back`
- 记录每题的改写查询、查询数量和改写耗时
- Multi-query Dense Recall@5 从 0.9667 提升到 1.0000
- Multi-query + Reranker Recall@5 为 1.0000

## 已完成的下一阶段三

加入答案级评估：

- 上下文相关性
- 答案事实一致性
- 引用准确率
- 答案完整性
- 无答案问题拒答准确率

已完成内容：

- 规则指标：答案点覆盖、引用存在率、引用合法率、引用来源覆盖率
- Qwen 裁判：相关性、事实一致性、完整性、引用准确性
- 原始 Hybrid 和 Multi-query + Reranker 的 30 题答案级对照
- 保存每道题的答案、引用、检索块和裁判原始结果

当前对照显示 Multi-query + Reranker 提升了 Dense Recall，但答案级引用指标出现下降。后续优化需要同时观察检索和生成结果。

## 已完成的下一阶段四

加入增量更新：

- 文档哈希比较
- 新文档增量索引
- 修改文档重新分块
- 删除文档同步清理向量
- 索引版本记录

已完成内容：

- 本地 SHA-256 文档哈希比较
- 新增和修改文档重新分块并向量 upsert
- 删除文档清理旧 chunk 和向量
- 保存分块参数、集合名称和每个文档的 chunk ID
- 使用临时 Milvus Lite 库验证新增、修改、删除和重复同步

## 已完成的下一阶段五

加入本地图谱基线，并将图证据接入统一问答入口：

- 使用 Qwen 按文档抽取实体和关系
- 使用 SQLite 保存实体、关系、chunk 证据和来源元数据
- 增加 `build-graph`、`graph-search` 和 `evaluate-graph`
- `ask --strategy graph` 将 Hybrid 候选与图证据使用 RRF 融合
- 纯图检索 Recall@5 最近一轮为 0.7000（重复运行范围为 0.7000～0.8333）
- Graph + Hybrid Recall@5 为 1.0000
- Graph 策略答案级规则评估的答案点覆盖率为 0.3083，引用存在率为 0.9667，引用合法率为 0.9667

报告文件：

- `experiments/graph_rag/retrieval_report.json`
- `experiments/graph_rag/retrieval_augmented_report.json`
- `experiments/answer_eval/graph/answer_report.json`

## 下一阶段六

已完成本阶段的第一轮图谱质量优化：

- 增加实体别名和英文缩写匹配
- 增加一跳关系邻居的 chunk 证据扩展
- 增加基于文档内容哈希的 Qwen 抽取缓存
- 图检索结果增加关系路径元数据
- 纯图 Recall@5 最近一轮为 0.8667
- Graph + Hybrid Recall@5 保持 1.0000
- 优化后答案级引用存在率和引用合法率均为 1.0000

新增报告：

- `experiments/graph_rag/retrieval_optimized_report.json`
- `experiments/graph_rag/retrieval_optimized_augmented_report.json`
- `experiments/answer_eval/graph/optimized_answer_report.json`

下一阶段接入 FastAPI/Streamlit 展示完整检索链路。Docker 或 WSL2 可用后，再把 SQLite 图后端替换为 Neo4j 或接入 LightRAG 做后端对照。

## 已完成的下一阶段七

加入 FastAPI 最小服务层：

- `GET /health`
- `POST /ask`
- `POST /graph/search`
- 请求参数包含检索策略、查询改写、Top-K 和本地索引路径
- 通过 TestClient 和真实 Uvicorn 启动完成验收

下一阶段实现 Streamlit 页面，展示答案、引用 chunk、实体和关系路径，并记录请求延迟。

## 已完成的下一阶段八

加入 Streamlit 本地实验页面：

- 切换 Dense、Hybrid、Rerank 和 Graph 策略
- 切换 original、multi-query 和 step-back 改写
- 展示答案、引用 chunk、来源 URL 和关系路径
- 展示证据数量、检索查询和本次耗时
- 通过 Streamlit 健康接口完成真实启动验收

下一阶段可以加入请求日志和实验对照页面，随后再考虑 Neo4j 或 LightRAG 后端迁移。

## 已完成的下一阶段九

加入本地请求观测：

- 使用 SQLite 保存请求时间、策略、查询改写、耗时和证据数量
- API 增加 `/metrics` 聚合接口
- 记录失败请求的错误信息
- 修复 FastAPI 线程池访问 SQLite 日志连接时的线程安全问题
- 全量测试达到 31 项通过

下一阶段在 Streamlit 页面增加策略对照表和历史请求趋势，再评估是否需要接入结构化日志或外部监控系统。

## 已完成的下一阶段十

完善 Streamlit 实验对照：

- 展示各策略请求次数、平均延迟和平均证据数量
- 展示最近请求记录及错误状态
- 读取 Dense、Hybrid、Rerank 和 Graph + Hybrid 评估报告
- 保留问答、引用 chunk 和图关系路径展示
- Streamlit 健康检查返回 `ok`

下一阶段可以整理 Docker/部署配置，或接入 Neo4j、LightRAG 做后端对照。

## 已完成的下一阶段十一

加入本地部署配置：

- 新增 `Dockerfile`
- 新增 `docker-compose.yml`
- Compose 同时启动 FastAPI 和 Streamlit
- API 服务增加健康检查
- 挂载 `data/` 和 `experiments/` 以保留索引和评估结果
- `.dockerignore` 排除 `.env`、测试文件和缓存

当前机器没有 Docker 命令，因此本阶段只完成配置静态验收。Docker 可用后再执行真实镜像构建和 Compose 健康检查。

下一阶段再考虑 Neo4j 或 LightRAG 后端对照。

## 已完成的下一阶段十二

完成 SQLite 图谱到 Neo4j 的迁移准备：

- 新增 `graph-export` 命令
- 导出实体、别名、chunk、MENTIONS 和 RELATED_TO 关系
- 生成 Neo4j 唯一约束语句
- 当前真实图谱导出 720 个实体、177 个 chunk、1571 条 mention 和 737 条关系
- 导出文件为 `data/graph/evidencebase_neo4j.cypher`

当前机器没有 Docker 和 Neo4j 服务，因此尚未执行在线导入。下一阶段在 Neo4j 可用后完成导入、查询适配和 SQLite/Neo4j 对照评估。

## 已完成的下一阶段十三

完成 Neo4j 查询后端适配：

- 增加可选依赖 `.[graph]`
- 新增 `Neo4jGraphIndex`
- 支持实体别名匹配和一到两跳关系扩展
- 新增 `neo4j-search` 命令
- 使用 Fake Driver 验证 Neo4j 记录到统一 chunk 结构的映射
- SQLite 默认后端和现有 API、Streamlit 流程保持不变

当前机器没有 Neo4j 服务，因此在线查询和延迟对照尚未执行。下一步是在 Docker 或 WSL2 中导入 `data/graph/evidencebase_neo4j.cypher`，再完成 SQLite 与 Neo4j 的真实对照评估。

## 已完成的下一阶段十四

补充 Neo4j Compose 环境：

- Neo4j 作为 `graph` profile 的可选服务
- 暴露 Browser 的 7474 端口和 Bolt 的 7687 端口
- 使用独立数据卷保存 Neo4j 数据和日志
- 增加 Neo4j 健康检查
- 默认 Compose 启动流程不自动启动 Neo4j

Docker 可用后执行 `docker compose --profile graph up --build`，导入 Cypher 后开始 SQLite 与 Neo4j 的真实对照。

## 已完成的下一阶段十五

加入 GitHub Actions 自动验收：

- Python 3.11 环境安装项目和开发依赖
- 执行源码编译检查
- 执行完整 pytest 测试
- 执行 pip 依赖检查
- Push 和 Pull Request 都会触发 CI

下一阶段在 GitHub CI 稳定后，再进行 Neo4j 在线对照和 LightRAG 评估。

## 已完成的下一阶段十六

完成 Neo4j 图谱导入命令：

- 新增 `neo4j-import --cypher data/graph/evidencebase_neo4j.cypher`
- 导入器跳过导出文件注释，逐条执行 Cypher 并报告导入语句数
- 增加导入器单元测试，SQLite 默认后端保持不变

当前机器仍没有 Docker 或 Neo4j 服务，因此只完成导入逻辑测试，未报告在线查询延迟。Neo4j 可用后，先执行导入，再运行 `neo4j-search` 和 SQLite/Neo4j Recall@5 对照。

## 已完成的下一阶段十七

加入 SQLite 与 Neo4j 图检索对照评估：

- 新增 `evaluate-graph-backends` 命令
- 在同一批标注问题上统计两个后端的 Recall@K、平均延迟和 P95 延迟
- 输出每道问题的命中情况和 chunk 结果
- 输出两个后端的命中一致数，便于定位迁移差异
- 增加 Fake Neo4j Driver 单元测试

当前机器没有 Neo4j 服务，因此本阶段只验证评估逻辑。服务可用后，导入图谱并执行该命令生成真实对照报告。

## 已完成的下一阶段十八

接入 LightRAG Server 对照适配器：

- 新增 `LightRAGHttpIndex`，调用 LightRAG `/query` 接口
- 请求启用 references 和 chunk content，统一映射为 EvidenceBase chunk 结构
- 新增 `lightrag-search` 命令
- 新增 `evaluate-lightrag`，复用 SQLite 与 Neo4j 对照评估逻辑
- LightRAG 作为可选 HTTP 服务，不加入主 Python 依赖
- 增加 Fake HTTP 响应测试

当前机器没有 LightRAG Server，因此只完成适配和测试，未报告 LightRAG 在线结果。启动 LightRAG 后设置 `LIGHTRAG_URL`，再运行 `evaluate-lightrag`。

## 已完成的下一阶段十九

补齐本地 LightRAG 运行环境：

- 安装 `lightrag-hku==1.5.8`
- 补齐 `PyJWT` 和 `bcrypt` 运行时依赖
- 新增 `.[lightrag]` 可选依赖组，便于重新安装
- `lightrag-server --help` 已验证服务入口可以加载

Docker Desktop 已安装，但 Docker Linux 引擎仍未启动。WSL2 发行版和系统功能状态需要管理员权限或系统重启后继续验证。

## 已完成的下一阶段二十

完成本地 LightRAG 服务启动验证：

- 使用 `DASHSCOPE_API_KEY` 配置 Qwen OpenAI 兼容接口
- LLM 和 Embedding 地址均配置为 DashScope compatible-mode
- 新增 `scripts/start_lightrag_local.ps1`
- `/health` 返回 HTTP 200
- LightRAG 日志确认 qwen-plus 和 text-embedding-v3 已加载

Docker Linux 引擎仍未启动，Neo4j 在线对照等待 WSL2 初始化完成。

## 已完成的下一阶段二十一

完成 LightRAG 真实知识库和评估：

- 向本地 LightRAG 导入 12 份 AI 工程文档
- 使用 30 个标注问题运行真实查询
- 修正 LightRAG 内部 reference ID 与 EvidenceBase 文档 ID 的映射
- LightRAG Recall@5 为 1.0000，平均延迟 487.71 ms，P95 延迟 622.05 ms
- SQLite 同批问题 Recall@5 为 0.9000，平均延迟 1418.54 ms
- 报告保存到 `experiments/graph_rag/lightrag_comparison.json`

Docker Desktop 日志仍报告 `WSL update required`，因此 Neo4j 服务和三后端完整对照尚未完成。

## 已完成的下一阶段二十二

完成 Docker、Neo4j 在线验证和真实 Neo4j 评估：

- 启动 WSL2 Ubuntu-22.04 后 Docker Engine 恢复，版本为 29.10.2
- Neo4j 5.26 Community 容器健康检查通过，7474 和 7687 端口可用
- 导入 3207 条 Cypher 语句
- `neo4j-search` 真实查询返回图证据
- 30 题 Neo4j Recall@5 为 0.7000，平均延迟 2807.66 ms，P95 延迟 3122.55 ms
- SQLite 同次对照 Recall@5 为 0.8667，平均延迟 1904.59 ms
- 结果保存到 `experiments/graph_rag/neo4j_comparison.json`

LightRAG 真实结果仍为 Recall@5 1.0000，平均延迟 487.71 ms。三后端结果已经分别完成，后续可整理最终对照报告并优化 Neo4j 查询。

## 已完成的下一阶段二十三

完成 Neo4j 查询评分优化：

- 支持实体名称和别名的包含匹配
- 提高直接实体 mention chunk 的评分权重
- 保留一到两跳关系扩展作为补充证据
- Neo4j Recall@5 从 0.7000 提升到 0.7333
- Neo4j 平均延迟从 2807.66 ms 降到 1596.82 ms
- P95 延迟为 2648.33 ms
- 优化报告保存到 `experiments/graph_rag/neo4j_optimized_comparison.json`

## 已完成的下一阶段二十四

新增三后端统一报告：

- 新增 `summarize-backends` 命令
- 读取 SQLite、优化后 Neo4j 和 LightRAG 真实报告
- 统一输出 Recall@K、平均延迟、P95 延迟
- 计算距最佳 Recall 的差值和相对最快延迟倍数
- 标记 Recall 最佳后端和延迟最快后端

## 已完成的下一阶段二十五

加入三后端答案级评估：

- SQLite 和 Neo4j 使用统一的证据上下文与 Qwen 生成流程
- LightRAG 保留服务端生成答案，同时统一映射引用证据
- 统计答案要点覆盖率、引用精确率、引用来源召回率和答案延迟
- 新增 `evaluate-backend-answers` 与 `summarize-answer-reports`
- Neo4j 工厂方法自动加载 `.env`，减少本地启动配置遗漏

本阶段代码与 CI 已验收。真实三后端答案评估需要 Docker Desktop 恢复 Neo4j 7687 端口后执行。

## 已完成的下一阶段二十六

修正三后端答案评估的引用归一化：

- 支持将 LightRAG 的 `[1]`、`[2]` 序号引用映射回实际 chunk ID
- 引用精确率和来源召回率会使用归一化后的 ID 计算
- 增加数值引用映射测试

本阶段本地测试 45 项全部通过，GitHub Actions 也已通过。Docker Desktop 与 LightRAG 当前仍未恢复，真实答案基线继续等待运行时服务可用。

## 已完成的下一阶段二十七

完成运行时恢复和三后端答案基线：

- 修复 Docker Desktop 后端未启动问题，恢复 Docker Linux Engine
- 启动 Neo4j 5.26，健康检查通过并重新导入 3207 条 Cypher 语句
- 重启 LightRAG 1.5.8，`/health` 返回 200
- 修正 LightRAG reference content 到本地 chunk ID 的映射
- 三后端答案报告保存到 `experiments/graph_rag/backend_answer_comparison.json`
- 当前基线中，SQLite 答案要点覆盖率为 0.3111，Neo4j 为 0.2194，LightRAG 为 0.3083
- 当前基线中，SQLite 引用来源召回率为 0.8833，Neo4j 为 0.7167，LightRAG 为 0.9500
- 当前基线中，LightRAG 平均延迟为 495.42 ms，SQLite 为 11018.45 ms，Neo4j 为 9415.01 ms

本阶段仍需注意 Qwen 生成结果具有随机性，后续优化应固定问题集并重复运行至少两次。
