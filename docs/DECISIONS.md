# EvidenceBase 决策记录

## ADR-001 使用独立项目和独立 Conda 环境

日期：2026-12-11

决定：使用 `D:\CodexWork\evidencebase` 和新的 `evidencebase` Conda 环境，不复用 `all-in-rag` 环境。

原因：All-in-RAG 环境已经包含教程依赖和本地修复。新项目需要独立记录依赖，避免教程代码和项目代码相互影响。

## ADR-002 首阶段采用 Milvus Lite 和 SQLite

日期：2026-12-11

决定：先使用 Milvus Lite 和 SQLite，等 Dense RAG、混合检索和评估跑通后再接入完整 Milvus 和 Neo4j。

原因：当前 Windows 环境没有检测到 Docker。Milvus Lite 可以先完成向量检索闭环，SQLite 可以保存文档和实验元数据。

## ADR-003 以 LightRAG 作为 Graph RAG 后端

日期：2026-12-11

决定：先自行完成 Dense RAG 和 Hybrid RAG，再把 LightRAG 接入统一的图检索接口。

原因：先建立可解释的 baseline，后续才能量化 Graph RAG 带来的变化。整个项目不直接依赖 LightRAG 的默认存储。

## ADR-004 生成模型使用 Qwen API

日期：2026-12-11

决定：使用现有的 `DASHSCOPE_API_KEY` 调用 Qwen 兼容接口。

原因：已有可用的 API 配置，能够先把工程重点放在数据、检索和评估上。

## ADR-005 首批数据使用 AI 工程资料

日期：2026-12-11

决定：第一批数据使用官方技术文档、公开论文、开源项目文档和个人学习资料。

原因：来源容易追溯，和学习目标一致，也适合设计版本、对比和多跳问题。

## ADR-006 使用 Qwen text-embedding-v4

日期：2026-12-11

决定：使用 Qwen OpenAI 兼容接口的 `text-embedding-v4`，向量维度固定为 1024。

原因：当前 API 密钥和北京兼容地址已经通过短文本调用验证。这样可以先保持生成模型和向量模型使用同一服务体系。

## ADR-007 使用 Qwen qwen3-rerank API

日期：2026-12-12

决定：Reranker 阶段使用 Qwen `qwen3-rerank` 兼容接口，对 Hybrid Top-10 候选重新排序。

原因：本地 `sentence-transformers` 依赖 Torch，当前 Windows 环境磁盘空间不足以完成安装。Qwen Rerank API 已经用当前密钥验证成功，能够保留候选数量、相关性分数和请求延迟等评估数据。

## ADR-008 统一问答入口的检索策略

日期：2026-12-13

决定：`ask` 默认使用 Dense 检索，并通过 `--strategy` 切换到 Hybrid 或 Rerank。Hybrid 和 Rerank 通过 `--chunks` 读取 BM25 所需的文本块文件。

原因：三种检索方案需要进入同一套上下文构造、引用和生成流程，才能直接比较答案质量。默认保留 Dense 可以兼容已经记录的命令和脚本。

## ADR-009 查询改写保留原问题

日期：2026-12-13

决定：Multi-query 最多保留三个检索查询，Step-back 最多保留原问题和一个背景问题。所有改写结果都保留原问题作为第一条查询，最终答案仍使用原问题生成。

原因：保留原问题可以避免改写模型遗漏专有名词和约束条件。多条查询的结果使用 RRF 去重融合，改写过程和查询数量写入评估报告。

## ADR-010 答案级评估使用规则指标和 Qwen 裁判

日期：2026-12-14

决定：答案评估同时保存可解释的规则指标和 Qwen 裁判结果。规则指标检查答案点覆盖和引用，Qwen 裁判输出相关性、事实一致性、完整性和引用准确性四个分数。

原因：规则指标方便复现和定位，模型裁判适合评估同义表达和答案完整性。两类结果同时保存可以避免只依赖单一自动指标。

## ADR-011 增量索引状态保存在 JSON

日期：2026-12-14

决定：增量索引使用 `data/index/index_state.json` 保存文档哈希、分块参数、集合名称和 chunk ID。新增或修改 chunk 使用 Milvus upsert，删除文档使用主键删除。只有内容或分块参数发生变化时才递增 `index_version`。

原因：当前项目使用 Milvus Lite 和 JSONL 数据文件，JSON 状态文件足以支持本地学习和重复同步，也便于检查每次索引变化。

## ADR-012 Graph RAG 首轮使用 SQLite 图后端

日期：2026-12-14

决定：Graph RAG 首轮使用 Qwen 实体关系抽取和 SQLite 图存储，不在当前阶段强制安装 Neo4j 或 LightRAG。`graph-search` 用于观察纯图证据，`ask --strategy graph` 使用 Hybrid 候选与图证据的 RRF 融合。

原因：当前 Windows 环境没有 Docker 和 Neo4j 服务。SQLite 可以保留实体、关系、chunk 证据和来源，便于测试、解释和替换后端。纯图召回与融合召回分开记录，能够区分实体规划损失和图增强效果。
