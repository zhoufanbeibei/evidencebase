# EvidenceBase

EvidenceBase 是一个面向 AI 工程资料的深度 RAG 学习与实践项目。

当前项目已经完成文本导入、Dense RAG、BM25、RRF、Qwen Reranker、统一问答入口、查询改写、答案级评估、增量更新和本地 Graph RAG 基线。

## 首次运行（Windows PowerShell）

运行 `docker compose up -d --build api ui` 后打开 [资料管理](http://127.0.0.1:8502)，在侧栏选择「资料管理」，导入一份可发送给模型的资料。切回「知识问答」并选择「个人资料库」。个人库由单个 Streamlit 进程维护和查询，独立于评测库。详见[管理与恢复说明](docs/DELIVERY.md#phase-331-个人资料管理)。

Compose 中实验库由 Streamlit 经 FastAPI 的 `/ask` 发起问答，由 API 独占 Milvus Lite。若要通过本地 CLI 更新或查询同一个向量库，先运行 `docker compose stop ui api`，完成后运行 `docker compose start api ui`。不要手动删除 LOCK 文件。单独启动 Streamlit 时可设置 `$env:EVIDENCEBASE_API_URL="http://127.0.0.1:8001"` 复用正在运行的 API。

在仓库根目录操作。已有环境可直接激活。保留现有 .env，在系统变量或 .env 设置 DASHSCOPE_API_KEY 并确认模型访问权限。sync 和问答会调用付费 API。以下初始化仅针对全新演示库。

```powershell
conda create -n evidencebase python=3.11 -y
conda activate evidencebase
python -m pip install -e ".[dev,graph]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
python scripts/bootstrap_data.py
python -m evidencebase sync --manifest data/manifests/source_manifest.jsonl --chunks data/chunks/initial.jsonl --uri data/evidencebase_milvus.db --state data/index/index_state.json
python scripts/preflight.py
python -m evidencebase ask --strategy hybrid --chunks data/chunks/initial.jsonl --uri data/evidencebase_milvus.db --question "What is RAG?"
```

校验 12 个 SHA-256，首次写入 177 块。若校验失败，先检查本地修改，脚本不会替换已有文件。基础问答无需 Docker。运行 `./scripts/start.ps1 ui` 打开 8502 页面，或 `./scripts/start.ps1 api` 启动 8001 接口，Ctrl+C 停止。同一 Milvus Lite 库请避免多个进程同时打开。启动 Neo4j 前先设置本地 NEO4J_PASSWORD，已有数据库沿用原凭据。LightRAG 另需安装 .[lightrag]，激活相应环境并将密钥设在进程环境中。

[交付标准与进度](docs/DELIVERY.md)

## 目标

- 管理来自官方文档、论文、开源项目和个人笔记的可追溯知识
- 支持向量检索、关键词检索和 Graph RAG
- 生成带来源引用的答案
- 支持文档版本、内容哈希和增量更新
- 用固定问题集比较不同检索方案
- 在 Windows 本地运行，优先使用 Milvus Lite 和 SQLite

## 当前默认方案

- 生成模型使用 Qwen API
- 首批知识库使用 AI 工程相关资料
- 向量数据库先使用 Milvus Lite
- 元数据和实验记录先使用 SQLite
- Graph RAG 先使用可追溯的 SQLite 基线，后续再接入 LightRAG 和 Neo4j
- 前端暂定 Streamlit
- API 暂定 FastAPI
- 使用独立的 `evidencebase` Conda 环境，不复用 `all-in-rag`

## 目录

- `docs/` 保存项目设计、数据来源、评估和决策记录
- `docs/PREPARATION_CHECKLIST.md` 保存前期准备状态
- `docs/NEXT_PHASE_PLAN.md` 保存下一阶段编码计划
- `data/` 保存原始资料、标准化文本、文本块、来源清单和评估集
- `src/evidencebase/` 保存业务代码
- `experiments/` 保存不同检索配置的结果
- `tests/` 保存必要的单元测试和集成测试

## 当前状态

1. 项目范围已确认
2. Windows 预检已完成
3. 用户级 `DASHSCOPE_API_KEY` 已检测到，但值没有被读取或输出
4. 当前机器没有可用的 `docker` 命令
5. 设计文档已完成
6. `evidencebase` Conda 环境已创建
7. Milvus Lite 和 SQLite 预检通过
8. 首批 12 份样本文档和 30 个评估问题已准备
9. 第一轮导入与分块切片已完成，生成 177 个文本块
10. Qwen Embedding 和 Milvus Lite 索引已完成
11. 真实查询已命中相关文本块
12. Qwen 已生成带引用块 ID 的回答
13. BM25 与 RRF 混合检索代码已加入
14. 30 个问题的 Dense 与 Hybrid Recall@K 评估命令已加入
15. Qwen Reranker 已接入并完成优化评估
16. `ask` 已支持 Dense、Hybrid 和 Rerank 三种检索策略
17. `ask` 已支持 original、multi-query 和 step-back 查询改写
18. 已加入规则指标和 Qwen 裁判的答案级评估
19. 已加入文档哈希比较、增量分块和向量同步
20. 已加入 Qwen 实体关系抽取和 SQLite Graph RAG
21. 已完成纯图检索与 Graph + Hybrid 融合评估

Graph RAG 基线和第一轮优化已完成。最近一次图谱包含 12 份文档、177 个 chunk、720 个实体和 737 条关系。实体边界由 Qwen 抽取，重建时可能有轻微变化。优化加入了实体别名、一跳关系扩展和抽取缓存。FastAPI 最小服务已接入。

## 当前命令

```powershell
conda activate evidencebase

python -m evidencebase ingest `
  --manifest data/manifests/source_manifest.jsonl `
  --output data/chunks/initial.jsonl

python -m evidencebase index `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --recreate

python -m evidencebase search `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --query "RAG definition" `
  --limit 3
```

中文查询建议使用 `--query-file`，并确保查询文件保存为 UTF-8。

问答命令使用同一个向量索引，并调用 Qwen 生成带引用的回答：

```powershell
python -m evidencebase ask `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --question "What is RAG?" `
  --limit 5
```

问答入口默认使用 Dense 检索。使用 Hybrid、Rerank 或 Graph 时，需要额外提供文本块文件。Graph 还需要 SQLite 图谱和向量库路径：

```powershell
python -m evidencebase ask `
  --strategy hybrid `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --question "What is RAG?" `
  --limit 5 `
  --rrf-k 60

python -m evidencebase ask `
  --strategy rerank `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --question "What is RAG?" `
  --candidate-limit 10 `
  --limit 5 `
  --rrf-k 60
```

在检索前加入查询改写：

```powershell
python -m evidencebase ask `
  --strategy hybrid `
  --rewrite multi-query `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --question "What is RAG?" `
  --limit 5 `
  --rrf-k 60
```

使用 Qwen Reranker 对 Hybrid Top-10 候选重新排序：

```powershell
python -m evidencebase rerank-search `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --query "Milvus Collection Index Search" `
  --candidate-limit 10 `
  --limit 5
```

生成 Reranker 评估报告：

```powershell
python -m evidencebase evaluate-retrieval `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --output experiments/reranker/retrieval_report.json `
  --top-k 5 `
  --rrf-k 60 `
  --with-rerank
```

查询改写评估使用 `--rewrite multi-query` 或 `--rewrite step-back`。结果分别保存在 `experiments/query_rewriting/multi_query/` 和 `experiments/query_rewriting/step_back/`。

答案级评估命令会生成答案点覆盖、引用合法率和可选的 Qwen 裁判分数：

```powershell
python -m evidencebase evaluate-answers `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --output experiments/answer_eval/multi_query_rerank/judge_report.json `
  --strategy rerank `
  --rewrite multi-query `
  --candidate-limit 10 `
  --limit 5 `
  --rrf-k 60 `
  --with-judge
```

增量同步命令会根据状态文件识别新增、修改和删除的文档：

```powershell
python -m evidencebase sync `
  --manifest data/manifests/source_manifest.jsonl `
  --chunks data/chunks/initial.jsonl `
  --state data/index/index_state.json `
  --uri data/evidencebase_milvus.db `
  --collection evidencebase_chunks `
  --chunk-size 800 `
  --chunk-overlap 120
```

构建本地图谱。每份文档抽取一次实体和关系，因此首轮构建会调用 Qwen 12 次：

```powershell
python -m evidencebase build-graph `
  --chunks data/chunks/initial.jsonl `
  --graph-db data/graph/evidencebase_graph.db `
  --recreate
```

查看纯图检索结果：

```powershell
python -m evidencebase graph-search `
  --graph-db data/graph/evidencebase_graph.db `
  --question "What is Graph RAG?" `
  --limit 5
```

Graph 策略会把 Hybrid 候选与图谱证据使用 RRF 融合，因此需要同时提供向量库、文本块和图谱：

```powershell
python -m evidencebase ask `
  --strategy graph `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --graph-db data/graph/evidencebase_graph.db `
  --collection evidencebase_chunks `
  --question "What is Graph RAG and why use it?" `
  --candidate-limit 10 `
  --limit 5
```

Graph 检索评估同时记录纯图结果和 Graph + Hybrid 结果：

```powershell
python -m evidencebase evaluate-graph `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --graph-db data/graph/evidencebase_graph.db `
  --output experiments/graph_rag/retrieval_augmented_report.json `
  --top-k 5
```

启动 FastAPI 服务：

```powershell
uvicorn evidencebase.api:app --host 127.0.0.1 --port 8001
```

接口包括 `/health`、`/ask`、`/graph/search` 和 `/metrics`。`/metrics` 返回按策略聚合的请求次数、平均耗时和平均证据数量。启动后可以访问 `http://127.0.0.1:8001/docs` 查看 OpenAPI 页面。

启动 Streamlit 页面：

```powershell
streamlit run src/evidencebase/ui.py --server.port 8502
```

访问 `http://127.0.0.1:8502`，可以切换检索策略、查看答案、引用 chunk、实体和关系路径。页面下方还会显示请求统计、最近请求和已保存实验报告的 Recall 对照。

导出 Neo4j Cypher：

```powershell
python -m evidencebase graph-export `
  --graph-db data/graph/evidencebase_graph.db `
  --output data/graph/evidencebase_neo4j.cypher
```

导出的脚本包含 Entity、Chunk、MENTIONS 和 RELATED_TO 数据。Neo4j 服务可用后，可在 Neo4j Browser 中执行该文件完成迁移。

Neo4j 服务和可选依赖准备好后，可以使用统一的图检索命令：

```powershell
pip install -e ".[graph]"
$env:NEO4J_URI="bolt://localhost:7687"
$env:NEO4J_USERNAME="neo4j"
$env:NEO4J_PASSWORD="your-password"
python -m evidencebase neo4j-search --question "What is RAG?" --limit 5
```

LightRAG Server 可以作为可选 HTTP 后端参与对照评估。服务启动后设置地址：

```powershell
pip install -e ".[lightrag]"
$env:LIGHTRAG_URL="http://127.0.0.1:9621"
$env:LIGHTRAG_API_KEY="your-api-key"
$env:LIGHTRAG_TIMEOUT="180"
python -m evidencebase lightrag-search --question "What is RAG?" --limit 5
python -m evidencebase evaluate-lightrag `
  --questions data/eval/questions.jsonl `
  --graph-db data/graph/evidencebase_graph.db `
  --chunks data/chunks/initial.jsonl `
  --output experiments/graph_rag/lightrag_comparison.json `
  --top-k 5
```

汇总三种后端的真实报告：

```powershell
python -m evidencebase summarize-backends `
  --sqlite experiments/graph_rag/neo4j_optimized_comparison.json `
  --neo4j experiments/graph_rag/neo4j_optimized_comparison.json `
  --lightrag experiments/graph_rag/lightrag_comparison.json `
  --output experiments/graph_rag/backend_summary.json
```

答案级三后端对照需要 Neo4j 和 LightRAG 服务同时运行：

```powershell
python -m evidencebase evaluate-backend-answers `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --graph-db data/graph/evidencebase_graph.db `
  --output experiments/graph_rag/backend_answer_comparison.json
```

完成三份答案报告后，可以用 `summarize-answer-reports` 汇总答案要点覆盖率、引用准确率和延迟。

也可以使用项目脚本启动本地 LightRAG。脚本从 `DASHSCOPE_API_KEY` 读取密钥：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_lightrag_local.ps1
```

Docker 可用后，可以使用 Compose 同时启动 API 和 Streamlit：

```powershell
docker compose up --build
```

API 地址为 `http://127.0.0.1:8001`，页面地址为 `http://127.0.0.1:8502`。Compose 会挂载 `data/` 和 `experiments/`，容器删除后仍保留本地索引与评估报告。

启用 Neo4j profile：

```powershell
$env:NEO4J_AUTH="neo4j/$env:NEO4J_PASSWORD"
docker compose --profile graph up --build
```

Neo4j Browser 地址为 `http://127.0.0.1:7474`，Bolt 地址为 `bolt://127.0.0.1:7687`。首次启动后执行 `data/graph/evidencebase_neo4j.cypher`，再运行 `neo4j-search`。

## 完整本地工作流

### 1. 配置环境

在项目根目录创建 `.env`，复制 `.env.example` 的内容并填入 `DASHSCOPE_API_KEY`。PowerShell 当前会话也可以临时设置：

```powershell
$env:PYTHONPATH = "src"
$env:DASHSCOPE_API_KEY = "your-key"
```

建议使用项目环境的 Python：

```powershell
conda activate evidencebase
python -m pip install -e ".[dev,graph]"
```

### 2. 准备知识库

`data/manifests/source_manifest.jsonl` 是文档清单，`data/raw/official_docs/all-in-rag/` 保存本地 Markdown 原文。重新切分文档：

```powershell
python -m evidencebase ingest `
  --manifest data/manifests/source_manifest.jsonl `
  --output data/chunks/initial.jsonl `
  --chunk-size 800 `
  --chunk-overlap 120
```

构建 Milvus Lite 向量索引：

```powershell
python -m evidencebase index `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --recreate
```

构建 SQLite 知识图谱：

```powershell
python -m evidencebase build-graph `
  --chunks data/chunks/initial.jsonl `
  --graph-db data/graph/evidencebase_graph.db `
  --recreate
```

### 3. 本地检索和问答

```powershell
python -m evidencebase search `
  --uri data/evidencebase_milvus.db `
  --query "什么是 RAG？" `
  --limit 5

python -m evidencebase ask `
  --strategy hybrid `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --question "如何提高 RAG 的召回效果？"
```

可选策略包括 `dense`、`hybrid`、`rerank` 和 `graph`。`rerank` 需要 Qwen 重排模型，`graph` 需要同时提供 `--chunks`、`--uri` 和 `--graph-db`。

### 4. API 和页面

本地直接启动 API：

```powershell
uvicorn evidencebase.api:app --app-dir src --host 127.0.0.1 --port 8001
```

另开 PowerShell 启动 Streamlit：

```powershell
streamlit run src/evidencebase/ui.py --server.port 8502
```

API 提供 `/health`、`/ask`、`/graph/search` 和 `/metrics`。页面地址是 `http://127.0.0.1:8502`。

### 5. 评估和优化

检索评估：

```powershell
python -m evidencebase evaluate-retrieval `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --output experiments/retrieval/baseline.json `
  --with-rerank
```

答案评估：

```powershell
python -m evidencebase evaluate-answers `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --uri data/evidencebase_milvus.db `
  --strategy hybrid `
  --output experiments/answer_eval/hybrid.json
```

每次修改切分、召回、重排或提示词后，都使用同一份 `questions.jsonl` 重跑并比较报告中的 Recall@K、答案要点覆盖率、引用精确率和延迟。

### 6. Docker 和 Neo4j

Docker Desktop 启动失败时先确认后端状态：

```powershell
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
docker info
```

`docker info` 能看到 `Operating System: Docker Desktop` 和 `Kernel Version: ... WSL2` 才表示 Linux 引擎已就绪。若提示 `dockerDesktopLinuxEngine` 管道不存在，通常是 Docker Desktop 尚未完成启动。若 `wsl --list --verbose` 中 `docker-desktop` 停止，可先启动 Docker Desktop，避免直接删除 WSL 数据。

只启动 Neo4j：

```powershell
$env:NEO4J_AUTH = "neo4j/$env:NEO4J_PASSWORD"
docker compose --profile graph up -d neo4j
docker compose --profile graph ps
```

导入本地 SQLite 图谱：

```powershell
$env:NEO4J_URI = "bolt://127.0.0.1:7687"
$env:NEO4J_USERNAME = "neo4j"
if (!$env:NEO4J_PASSWORD) { throw "Set NEO4J_PASSWORD first" }
python -m evidencebase neo4j-import --cypher data/graph/evidencebase_neo4j.cypher
python -m evidencebase neo4j-search --question "What is RAG?" --limit 5
```

首次启动 API/UI 的 Compose 构建还需要拉取 `python:3.11-slim`。如果出现 `auth.docker.io` 超时，可以先单独执行 `docker pull python:3.11-slim`，确认 Docker Hub 网络可用后再执行 `docker compose up --build`。Neo4j 镜像和 API/UI 镜像是独立拉取的。

### 7. 三后端对照

LightRAG 需要单独启动本地服务：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_lightrag_local.ps1
```

确认 `http://127.0.0.1:9621/health` 返回 200 后，再执行 LightRAG 检索评估。Neo4j 和 LightRAG 同时可用时运行答案级对照：

```powershell
python -m evidencebase evaluate-backend-answers `
  --questions data/eval/questions.jsonl `
  --chunks data/chunks/initial.jsonl `
  --graph-db data/graph/evidencebase_graph.db `
  --output experiments/graph_rag/backend_answer_comparison.json
```

已完成的检索对照报告位于 `experiments/graph_rag/`。其中 `lightrag_comparison.json`、`neo4j_optimized_comparison.json` 和 `backend_summary.json` 用于记录真实后端的 Recall@5 与延迟。答案级评估必须在服务同时在线时重新生成，不能用旧报告替代。

### 8. 增量更新

修改清单或新增原文后，使用同步命令：

```powershell
python -m evidencebase sync `
  --manifest data/manifests/source_manifest.jsonl `
  --chunks data/chunks/initial.jsonl `
  --state data/index/index_state.json `
  --uri data/evidencebase_milvus.db
```

它会根据文档哈希处理新增、变更和删除的文档，避免每次都重建全部索引。
