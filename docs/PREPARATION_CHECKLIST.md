# EvidenceBase 前期准备清单

## 已完成

- [x] 确认项目主题和首批知识库范围
- [x] 确认 Qwen API 作为生成模型
- [x] 创建 `D:\CodexWork\evidencebase`
- [x] 创建数据、文档、代码、实验和测试目录
- [x] 写入项目说明
- [x] 写入架构设计
- [x] 写入数据来源计划
- [x] 写入评估计划
- [x] 写入技术决策记录
- [x] 创建 `evidencebase` Conda 环境
- [x] 验证 Python 3.11
- [x] 验证用户级 `DASHSCOPE_API_KEY` 可被新环境读取
- [x] 验证 SQLite
- [x] 验证 Milvus Lite
- [x] 验证基础依赖没有冲突
- [x] 验证设计文档为 UTF-8
- [x] 扫描项目文件，没有发现密钥写入

## 第一轮 Vibecoding 前的剩余准备

- [x] 确认 Qwen 聊天模型名称和兼容接口地址
- [x] 确认 Qwen Embedding 是否可用，使用 `text-embedding-v4` 和 1024 维
- [x] 准备 10～15 份首批样本文档
- [x] 为首批文档填写来源清单和许可证字段
- [x] 创建 30 个基线评估问题
- [x] 安装第一轮业务依赖
- [x] 创建最小 Python 包入口

## 后续基础设施

- [ ] 安装 Docker Desktop 或配置 WSL2
- [ ] 接入完整 Milvus 服务
- [ ] 接入 Neo4j
- [ ] 接入 LightRAG 图索引

## 第一轮实现切片

- [x] 创建可安装的 Python 包
- [x] 实现来源清单读取
- [x] 实现 UTF-8 文档读取和递归分块
- [x] 生成 177 个带来源元数据的文本块
- [x] 实现 Qwen `text-embedding-v4` 批量 Embedding
- [x] 建立 Milvus Lite Collection
- [x] 写入 177 个向量和文本块元数据
- [x] 实现 Top-K 向量搜索
- [x] 修复新进程打开 Collection 后需要 `load()` 的问题
- [x] 修复 Windows GBK 输出中文命中的问题
- [x] 实现证据上下文构造
- [x] 实现 Qwen 生成和引用提示
- [x] 实现 `ask` 问答命令并完成真实 API 验证
- [x] 实现 BM25 关键词检索
- [x] 实现 RRF 结果融合
- [x] 实现 `hybrid-search` 命令并完成真实查询验证
- [x] 跑通 30 个问题的 Dense 与 Hybrid Recall@5 评估
- [x] 保存首轮检索评估报告
- [x] 接入 Qwen `qwen3-rerank`
- [x] 完成 Hybrid + Reranker 的 30 题评估
- [x] 保存 Reranker 召回和延迟结果
- [x] 将 Dense、Hybrid 和 Rerank 统一到 `ask --strategy`
- [x] 完成统一问答入口的 30 题检索回归
- [x] 实现 original、multi-query 和 step-back 查询改写
- [x] 完成查询改写的 30 题对照评估
- [x] 实现答案级规则指标
- [x] 接入 Qwen 答案裁判并完成 30 题对照
- [x] 实现文档 SHA-256 哈希比较
- [x] 实现新增、修改和删除文档的增量同步
- [x] 保存索引状态和文档 chunk ID
- [x] 完成增量同步临时库验收
- [x] 实现 Qwen 实体关系抽取
- [x] 实现 SQLite 图谱和 chunk 证据关联
- [x] 实现纯图检索与 Graph + Hybrid 融合
- [x] 完成 Graph RAG 30 题 Recall@5 和答案级验收
