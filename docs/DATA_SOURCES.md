# EvidenceBase 数据来源计划

## 1. 数据范围

首批知识库围绕 AI 工程和 RAG 开发，优先选择稳定、权威、可追溯的资料。

## 2. 首批来源

### 官方文档

- LangChain：https://github.com/langchain-ai/langchain
- LangGraph：https://github.com/langchain-ai/langgraph
- LlamaIndex：https://github.com/run-llama/llama_index
- Milvus：https://github.com/milvus-io/milvus
- Neo4j：https://github.com/neo4j/neo4j
- LightRAG：https://github.com/HKUDS/LightRAG
- Qwen：https://github.com/QwenLM/Qwen

### 教程和个人资料

- All-in-RAG 教程中的学习笔记
- C1、C2 实验代码和运行记录
- 自己整理的报错、排查过程和实验结论
- 后续自行编写的检索对比报告

### 论文

- RAG、Graph RAG、Hybrid Search、Reranking 和 Agent 相关的公开论文
- 优先记录论文标题、作者、arXiv ID、发布日期和 PDF 地址

## 3. 来源记录要求

每份资料都要记录：

```text
document_id
title
source_type
source_url
license
version
retrieved_at
content_hash
language
tags
```

## 4. 文件生命周期

```text
data/raw/
    原始下载文件，保持来源原样

data/normalized/
    清洗后的统一文本

data/chunks/
    带元数据的文本块

data/manifests/
    文档清单、哈希和处理状态
```

原始文件不直接覆盖。文档变化时通过内容哈希判断是否需要重新解析和重新索引。

## 5. 第一批数据规模

- 10～15 份文档用于最小闭环
- 50～100 份文档用于正式评估
- 2,000～10,000 个文本块作为阶段目标
- 100～200 个人工审核问题作为完整评估集

## 6. 使用边界

公开资料必须保存来源地址和许可证信息。评估集中的标准答案只保存必要的摘要和来源 ID，不复制大段受版权保护的原文。
