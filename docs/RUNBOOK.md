# EvidenceBase 使用手册

## 日常启动与停止

按 [README](../README.md) 首次构建。以后在仓库根目录运行以下 PowerShell 命令。系统变量刚改过时请新开终端，并确认当前进程没有覆盖 .env 的旧值。

```powershell
docker info
docker compose up -d --wait api ui
Invoke-RestMethod http://127.0.0.1:8001/health
Invoke-RestMethod http://127.0.0.1:8502/_stcore/health
```

两个服务均应 healthy。健康检查只说明服务响应。登录模型平台确认所选模型可用、有额度。代码更新后加 --build，修改密钥后重新创建服务。用完运行 `docker compose stop ui api`。数据目录保留在宿主机。

## 第一次使用个人库

1. 在[工作台](http://127.0.0.1:8502)选择「资料管理」，一次上传一个 MD、UTF-8 TXT、HTML、带文字层 PDF、DOCX 或 PY，限制 10 MiB。等待任务结束，记录版本与块数。近期任务最多显示 30 条。
2. 在「知识问答」选择「个人资料库」，先用 hybrid、original、Top-K 5 问一个答案可在原文中找到的问题。在「资料浏览」核对来源，在「关键词调试」看专用名词是否命中，在「图谱探索」查看抽取关系。
3. 对照回答、实际上下文和引用。API 实验库可打开 [Swagger](http://127.0.0.1:8001/docs) 试用 POST /ask 并设置 details 为 true。citations 是返回候选，generation.context_ids 是模型读到的块，generation.cited_ids 是解析出的引用。outside_context 为空仍需核实原文是否支持结论。
4. 文件名区分大小写。同名更新需确认覆盖。删除也要确认，完成后检查同步版本并重新提问。若中断，先恢复同步再问。删除不会清除电脑原文件、历史提问或服务商记录。
5. 「请求监控」核查本次请求。用「实验对照」分析固定评测数据，该页不会评测你的个人库。

文档可能发往模型服务进行向量化、图谱抽取及问答。请勿上传密钥、敏感笔记或未授权资料。端口绑定本机，未提供多用户鉴权。

## 从空目录恢复公开实验库

仅用于全新克隆且已构建镜像的环境。下载 12 份固定原文并校验 SHA-256，首次同步生成 177 块。加图谱会调用生成模型并产生费用。每条命令成功后再执行下一条。

```powershell
docker compose stop ui api
docker compose run --rm --no-deps -v "${PWD}/scripts:/checks:ro" api python /checks/bootstrap_data.py
docker compose run --rm --no-deps api python -m evidencebase sync --manifest data/manifests/source_manifest.jsonl --chunks data/chunks/initial.jsonl --uri data/evidencebase_milvus.db --state data/index/index_state.json --graph-db data/graph/evidencebase_graph.db
docker compose run --rm --no-deps -v "${PWD}/scripts:/checks:ro" api python /checks/preflight.py
docker compose up -d --wait api ui
```

回到「知识问答」选择「实验库」，询问“什么是 RAG？”，检查引用能否追溯。207 篇扩展库的恢复与评估命令单独记录在[交付记录](DELIVERY.md)。

### 不使用 Docker

在独立克隆目录、Python 3.11 环境安装 `python -m pip install -e ".[dev,graph]"`，配置同一密钥。运行 `python scripts/bootstrap_data.py`，再执行上面从 `python -m evidencebase sync` 开始的整段参数，随后运行 `python scripts/preflight.py` 和 `./scripts/start.ps1 ui`。不要和容器共享已打开的库或混用不同系统的绝对路径。Neo4j 和 LightRAG 是可选实验，配置方式见[命令存档](CLI_REFERENCE.md)。

## 数据保护与排障

| 现象 | 处理 |
|---|---|
| Open local milvus failed | 先查 docker compose ps 和 docker compose logs --tail 80 api ui。停止占用同一路径的 CLI 或重复 UI，确认路径、权限与磁盘空间，再重启。实验库由 API 独占，禁止手删 LOCK。 |
| 文件导入后仍是旧答案 | 检查当前库、任务状态和版本。执行「检查服务」和「只读审计」，备份并确认差异后再「修复并复检」。空库修复可能清空受管副本。 |
| 模型请求失败 | 检查环境变量、模型权限、余额、限流和网络。保留错误类型，分享日志前去除私密信息。 |
| 原文校验失败 | 保留现有文件，核对清单和本地修改，在独立目录恢复固定版本。不要跳过哈希验证。 |

备份先停止 UI、API 及 CLI 写入。Compose 个人库在 data/index/personal-docker，独立 UI 未设 EVIDENCEBASE_API_URL 时在 data/index/personal。复制整个对应目录至独立位置，恢复时保留当前副本，在原运行方式下整体还原并做只读审计。实验库应一起备份原文、清单、块、状态、向量和图文件。外部数据库需单独备份。
