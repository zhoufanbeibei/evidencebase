from __future__ import annotations

import time
from contextlib import nullcontext
import json
import sqlite3
import os
import requests

from evidencebase.explorer import explore
from evidencebase.library import LOCK, Library
from evidencebase.library_ui import manage
from pathlib import Path

import streamlit as st

from evidencebase.query import answer_question_with_trace
from evidencebase.request_log import RequestLogger


st.set_page_config(page_title="EvidenceBase", page_icon="🔎", layout="wide")
request_logger = RequestLogger.from_env()


def _render_hit(hit: dict, index: int) -> None:
    entity = hit["entity"]
    title = f"{index}. {entity['chunk_id']} · score {hit.get('fusion_score', hit.get('score', 0)):.4f}"
    with st.expander(title):
        st.write(f"**标题**：{entity['title']}")
        st.write(f"**来源**：{entity['source_url']}")
        st.text(entity["text"])
        if hit.get("graph_entities"):
            st.write("**图谱实体**")
            st.write(", ".join(hit["graph_entities"]))
        if hit.get("graph_relations"):
            st.write("**关系路径**")
            st.json(hit["graph_relations"])


def _render_dashboard() -> None:
    st.subheader("请求与实验概览")
    summaries = request_logger.summary()
    if summaries:
        st.dataframe(summaries, use_container_width=True, hide_index=True)
    else:
        st.caption("还没有请求日志")

    report_specs = [
        ("Dense", Path("experiments/baseline/retrieval_report.json"), "dense"),
        ("Hybrid", Path("experiments/baseline/retrieval_report.json"), "hybrid"),
        ("Rerank", Path("experiments/reranker/retrieval_report.json"), "rerank"),
        (
            "Graph + Hybrid",
            Path("experiments/graph_rag/retrieval_optimized_augmented_report.json"),
            "graph_augmented",
        ),
    ]
    rows = []
    for label, path, key in report_specs:
        if not path.exists():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        metric = report.get(key)
        if metric is None:
            continue
        rows.append(
            {
                "strategy": label,
                "source_hit_at_k": metric.get("recall_at_k"),
                "report": str(path),
            }
        )
    if rows:
        st.dataframe(rows, use_container_width=True, hide_index=True)

    recent = request_logger.recent()
    if recent:
        with st.expander("最近请求"):
            st.dataframe(recent, use_container_width=True, hide_index=True)


def main() -> None:
    st.title("EvidenceBase")
    st.caption("可追溯的本地 RAG 与 Graph RAG 实验台")

    page = st.sidebar.radio("工作区", ["知识问答", "资料管理", "资料浏览", "关键词调试", "图谱探索", "实验对照", "请求监控"])
    lib = Library("data/index/personal-docker" if os.getenv("EVIDENCEBASE_API_URL") else "data/index/personal")
    if page == "资料管理":
        manage(lib)
        return
    personal = st.sidebar.radio("知识库", ["实验库", "个人资料库"]) == "个人资料库"
    if personal and page not in ("实验对照", "请求监控") and (lib.pending() or not lib.documents()):
        st.info("请先在资料管理中导入文档或恢复同步。")
        return

    with st.sidebar:
        st.header("检索配置")
        strategy = st.selectbox(
            "检索策略",
            ["dense", "hybrid", "rerank", "graph", "adaptive"],
            index=1,
        )
        rewrite = st.selectbox(
            "查询改写",
            ["decompose"] if strategy == "adaptive" else ["original", "multi-query", "step-back", "auto", "decompose"],
        )
        document_id = None
        if strategy in {"adaptive", "hybrid"}:
            document_id = st.text_input("限定文档 ID（可选）").strip() or None
        limit = st.slider("返回 Top-K", min_value=1, max_value=10, value=5)
        candidate_limit = st.slider(
            "候选数量",
            min_value=limit,
            max_value=30,
            value=max(10, limit),
        )
        context_bytes = None
        if st.checkbox("压缩证据上下文"):
            context_bytes = st.number_input("证据预算（UTF-8 字节）", min_value=256, value=4096)
        if personal:
            uri, chunks, graph_db = map(str, (lib.uri, lib.chunks, lib.graph))
            collection = "personal"
        else:
            uri = st.text_input("Milvus Lite 路径", "data/evidencebase_milvus.db")
            chunks = st.text_input("文本块路径", "data/chunks/initial.jsonl")
            graph_db = st.text_input("图谱路径", "data/graph/evidencebase_graph.db")
            collection = st.text_input("Collection", "evidencebase_chunks")
        show_dashboard = st.checkbox("显示请求和实验概览", value=True)

    if page == "请求监控":
        _render_dashboard()
        return
    if page != "知识问答":
        try:
            explore(page, Path(chunks), Path(graph_db), limit)
        except (OSError, ValueError, sqlite3.Error) as error:
            st.error(str(error))
        return
    if show_dashboard:
        _render_dashboard()

    question = st.text_area(
        "问题",
        placeholder="例如：What is Graph RAG and why use it?",
        height=100,
    )
    submitted = st.button("开始检索", type="primary", disabled=not question.strip())
    if not submitted:
        st.info("输入问题后开始检索。")
        return

    started = time.perf_counter()
    trace = {}
    api_url = os.getenv("EVIDENCEBASE_API_URL")
    if api_url and not personal:
        try:
            response = requests.post(
                api_url.rstrip("/") + "/ask",
                json={
                    "context_bytes": context_bytes,
                    "question": question.strip(), "strategy": strategy, "rewrite": rewrite,
                    "uri": uri, "chunks": chunks, "graph_db": graph_db, "document_id": document_id,
                    "collection": collection, "limit": limit, "candidate_limit": candidate_limit,
                },
                timeout=(5, 180),
            )
            if response.status_code == 400:
                st.error(response.json()["detail"])
                return
            response.raise_for_status()
            result = response.json()
        except requests.RequestException as error:
            st.error(f"问答服务请求失败，请检查 API 容器和日志。{error}")
            return
        trace = result.get("generation", {})
        answer, hits, queries = result["answer"], result["hits"], result["retrieval_queries"]
    else:
        try:
            with LOCK if personal else nullcontext():
                if personal and (lib.pending() or not lib.documents()):
                    raise ValueError("资料库已变化，请检查同步状态。")
                answer, hits, queries = answer_question_with_trace(
                    context_bytes=context_bytes, trace=trace,
                    question=question.strip(),
                    document_id=document_id,
                    uri=Path(uri),
                    collection_name=collection,
                    limit=limit,
                    strategy=strategy,
                    chunks_path=Path(chunks),
                    graph_db=Path(graph_db),
                    candidate_limit=candidate_limit,
                    rewrite_strategy=rewrite,
                )
        except (OSError, ValueError, RuntimeError) as error:
            request_logger.record(
                question.strip(), strategy, rewrite,
                (time.perf_counter() - started) * 1000, 0, str(error),
            )
            st.error(str(error))
            return
        request_logger.record(
            question.strip(), strategy, rewrite, (time.perf_counter() - started) * 1000, len(hits),
        )

    elapsed_ms = (time.perf_counter() - started) * 1000
    metric_columns = st.columns(3)
    metric_columns[0].metric("策略", hits[0].get("route", strategy) if hits else strategy)
    metric_columns[1].metric("证据数量", len(hits))
    metric_columns[2].metric("耗时", f"{elapsed_ms:.0f} ms")

    if trace:
        st.caption(
            f"{trace['model']} · 输入 {trace['input_tokens']} / 输出 {trace['output_tokens']} Token"
            f" · 送入模型 {len(trace['context_ids'])}/{len(hits)} 块，共 {trace['context_bytes']} 字节"
        )
        if trace.get("outside_context"):
            st.warning("以下引用未出现在送入模型的证据中：" + "、".join(trace["outside_context"]))
        with st.expander("生成用量与实际证据 ID"):
            st.json(trace)
    st.subheader("回答")
    st.markdown(answer)
    st.subheader("检索查询")
    st.write(queries)
    st.subheader("证据与关系路径")
    for index, hit in enumerate(hits, start=1):
        _render_hit(hit, index)


if __name__ == "__main__":
    main()
