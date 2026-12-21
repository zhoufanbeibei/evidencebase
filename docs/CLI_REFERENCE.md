# 历史实验命令存档

保留各开发阶段的参数和示例。环境状态、模型、指标名称与路径以对应阶段为准。旧 Recall@5 表示来源 Hit@5。
日常启动见[使用手册](RUNBOOK.md)。以下命令仅在项目根目录的隔离副本执行，先停止占用同一文件的服务。重建会覆盖索引，输出路径也可能覆盖历史结果。

## 命令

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
