import os
import sqlite3
from contextlib import closing

import requests
import streamlit as st

from evidencebase.incremental import load_index_state
from evidencebase.library import FORMATS


def manage(lib):
    st.subheader("个人资料库")
    st.caption("与实验库分开保存。导入和更新会将文档内容发送给已配置的向量与图谱模型。")
    state = load_index_state(lib.state)
    version = state.get("index_version", 0)
    docs = lib.documents()
    names = [d.title for d in docs]
    pending = lib.pending()
    a, b, c = st.columns(3)
    a.metric("文档", len(docs))
    b.metric("文本块", sum(len(d["chunk_ids"]) for d in state["documents"].values()))
    c.metric("索引版本", version)
    if pending:
        st.warning("有未完成的同步，个人库问答已暂停。检查模型与服务后点击恢复同步。")
    if "task_result" in st.session_state:
        result = st.session_state.pop("task_result")
        if result.get("ok", True):
            st.success("操作完成")
        else:
            st.warning("发现索引差异，请核对报告后再修复。")
        with st.expander("本次任务报告", expanded=not result.get("ok", True)):
            st.json(result)

    def run(action, *args, **kwargs):
        with st.status("正在处理，请等待任务结束…", expanded=True) as status:
            try:
                result = lib.run(action, version, *args, progress=st.write, **kwargs)
            except Exception as exc:
                status.update(label="任务失败", state="error")
                st.error(str(exc) if type(exc) is ValueError else
                         f"{type(exc).__name__} · 请检查模型额度、连接和文件权限。")
                if lib.pending():
                    st.warning("任务已保留，请刷新后恢复同步。")
                st.stop()
        st.session_state.task_result = result
        st.rerun()

    if docs:
        st.dataframe([{"文件": d.title, "版本": d.version,
                       "块数": len(state["documents"].get(d.document_id, {}).get("chunk_ids", [])),
                       "导入时间 (UTC)": d.retrieved_at} for d in docs], hide_index=True)
        st.caption("在侧栏选择「个人资料库」即可问答、浏览或查看图谱。")
    if st.button("恢复同步" if pending else "增量同步", disabled=not (docs or pending)):
        run("sync")

    if not pending:
        left, right = st.columns(2)
        with left:
            file = st.file_uploader("新增或更新文档 · 单文件最多 10 MiB", type=FORMATS, max_upload_size=10)
            if file:
                replace = file.name in names
                approved = replace and st.checkbox(f"覆盖 {file.name} 的现有版本", key=f"replace-{version}-{file.file_id}")
                if st.button("更新文档" if replace else "导入文档", type="primary", key=f"save-{version}-{file.file_id}", disabled=replace and not approved):
                    run("import", file.name, file.getvalue(), confirmed=approved)
        with right:
            if names:
                name = st.selectbox("移除文档", names)
                confirmed = st.checkbox(f"永久删除 {name} 的本地副本与索引", key=f"delete-{version}-{name}")
                if st.button("删除文档", key=f"remove-{version}-{name}", disabled=not confirmed):
                    run("delete", name, confirmed=True)

    with st.expander("服务健康与一致性检查", expanded=True):
        st.caption("本地检查覆盖清单对应的索引状态、文本块、SQLite 和 Milvus。外部副本需单独审计与修复。")
        targets = st.multiselect("纳入检查的专用副本", [
            key for key, env in (("neo4j", "PERSONAL_NEO4J_URI"), ("lightrag", "PERSONAL_LIGHTRAG_URL"))
            if os.getenv(env)
        ], placeholder="默认仅本地")
        if st.button("检查服务"):
            url = os.getenv("EVIDENCEBASE_API_URL")
            if url:
                try:
                    response = requests.get(url.rstrip("/") + "/health", timeout=4)
                    response.raise_for_status()
                    st.success("问答 API 可达")
                except requests.RequestException:
                    st.error("问答 API 不可达")
            else:
                st.info("当前使用进程内问答")
            if lib.graph.exists():
                try:
                    with closing(sqlite3.connect(lib.graph.as_uri() + "?mode=ro", uri=True)) as db:
                        st.write("SQLite", db.execute("PRAGMA quick_check").fetchone()[0])
                except sqlite3.Error:
                    st.error("SQLite 不可读，请检查图谱文件。")
            st.write("Milvus 文件", "已存在，请运行审计验证可读性" if lib.uri.exists() else "未建库")
        if version and not pending:
            if st.button("只读审计"):
                run("audit", targets=targets)
            approved = st.checkbox("确认按本地快照修复所选索引，删除多余记录。空库会清空所选副本。",
                                   key=f"repair-{version}-{sorted(targets)}")
            if st.button("修复并复检", key=f"fix-{version}-{sorted(targets)}", disabled=not approved):
                run("repair", confirmed=True, targets=targets)

    st.markdown("#### 最近任务")
    if tasks := lib.history():
        st.dataframe(tasks, hide_index=True, column_config={
            "time": "开始时间 (UTC)", "action": "操作", "status": "状态",
            "error": "错误类型", "version": "版本", "ms": "耗时 (ms)",
        })
    else:
        st.caption("还没有任务。先导入一份文档。")
