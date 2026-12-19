import json
import sqlite3
from contextlib import closing
from pathlib import Path

import streamlit as st

from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.ingestion.pipeline import load_chunks


def explore(page, chunks_path, graph_db, limit):
    st.subheader(page)
    if page == "实验对照":
        rows = []
        for name in ("regression", "auto"):
            report = json.loads(Path(f"experiments/ranking/{name}.json").read_text(encoding="utf8"))
            for strategy in ("dense", "hybrid"):
                rows.append({"策略": strategy, "改写": report["rewrite"]["strategy"],
                             **report[strategy]["source_metrics"]})
        st.caption("历史 30 题 · Top-5 · 每个来源仅首次出现计分。命中任一来源与找齐所有来源分别统计。")
        st.dataframe(rows, hide_index=True)
        return
    if page == "图谱探索":
        st.caption("SQLite 快照。sync 后需重新 build-graph，外部图数据库需另行更新。")
        if not graph_db.is_file():
            st.info("请先构建 SQLite 图谱。")
            return
        with closing(sqlite3.connect(graph_db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            names = [row[0] for row in db.execute("SELECT DISTINCT name FROM entities ORDER BY name")]
            name = st.selectbox("实体", names)
            rows = db.execute("""
                SELECT a.name, r.relation_type, b.name, r.chunk_id, c.text
                FROM relations r JOIN entities a ON a.entity_id=r.source_entity_id
                JOIN entities b ON b.entity_id=r.target_entity_id
                JOIN chunks c ON c.chunk_id=r.chunk_id
                WHERE a.name=? OR b.name=? ORDER BY r.chunk_id LIMIT ?
            """, (name, name, limit)).fetchall()
        if not rows:
            st.info("该实体没有关联关系。")
        for source, relation, target, chunk, text in rows:
            with st.expander(f"{source} → {relation} → {target} · {chunk}"):
                st.text(text)
        return
    if not chunks_path.is_file():
        st.info("请先导入文档。")
        return
    chunks = load_chunks(chunks_path)
    docs = {item["document_id"]: item["title"] for item in chunks}
    st.caption(f"{len(docs)} 份文档 · {len(chunks)} 个文本块")
    if page == "资料浏览":
        doc = st.selectbox("文档", sorted(docs), format_func=docs.get)
        for item in chunks:
            if item["document_id"] == doc:
                with st.expander(item["chunk_id"]):
                    st.write(item["source_url"])
                    st.text(item["text"])
    elif chunks:
        query = st.text_input("关键词")
        if query.strip():
            for hit in BM25KeywordIndex(chunks).search(query, limit):
                with st.expander(f"{hit['chunk_id']} · BM25 {hit['score']:.3f}"):
                    st.text(hit["entity"]["text"])
