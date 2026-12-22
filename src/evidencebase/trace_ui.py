"""Display one completed request without re-running retrieval or generation."""
import streamlit as st


STAGES = {"dense": "向量", "bm25": "BM25", "rrf": "混合 RRF",
          "graph": "图谱", "graph_rrf": "图谱融合"}
TIMES = {"plan": "路由与改写", "setup": "准备索引与客户端", "retrieval": "分支检索",
         "candidates": "合并与截取", "reranked": "重排序", "context": "组装上下文", "answer": "生成回答"}


def ranking(details, hits, trace):
    final = {hit["entity"]["chunk_id"]: i for i, hit in enumerate(hits, 1)}
    reranked = {row["id"]: (i, row["score"]) for i, row in enumerate(details.get("reranked", []), 1)}
    rows = []
    for i, item in enumerate(details["candidates"], 1):
        key = item["id"]
        row = {"块 ID": key, "候选名次": i, "候选分": item["score"]}
        if "reranked" in details:
            rank, score = reranked.get(key, (None, None))
            row.update({"重排名次": rank, "上升位次": i - rank if rank else None, "重排分": score})
        row.update({"最终名次": final.get(key), "送入模型": key in trace["context_ids"],
                    "答案引用": key in trace["cited_ids"]})
        rows.append(row)
    return rows


def render(answer, hits, trace, details, elapsed_ms):
    context = trace["context_ids"]
    evidence_hits = hits + details.get("expanded", [])
    cited = trace["cited_ids"]
    valid = [k for k in cited if k in context]
    cols = st.columns(4)
    cols[0].metric("实际路线", details["route"])
    cols[1].metric("送入模型 / 可用块", f"{len(context)} / {len(evidence_hits)}")
    cols[2].metric("上下文内引用", len(valid))
    cols[3].metric("请求耗时", f"{elapsed_ms / 1000:.2f} 秒")
    st.subheader("回答")
    st.markdown(answer)
    if trace["outside_context"]:
        st.warning("以下引用未送入模型，无法据此核对原文：" + "、".join(trace["outside_context"]))
    if not cited:
        st.caption("回答中未识别到块 ID 引用。")

    evidence, retrieval, ranks, cost = st.tabs(["引用与上下文", "检索路径", "排名变化", "耗时与用量"])
    with evidence:
        budget = details["budget"]
        st.caption(f"上下文 {trace['context_bytes']} 字节 · " +
                   (f"预算 {budget} 字节" if budget else "完整模式") +
                   " · 引用 ID 匹配仅说明来源可查，仍需核对原文。")
        with st.expander("查看实际送入模型的上下文"):
            st.text(details["context"])
        for i, hit in enumerate(evidence_hits, 1):
            doc = hit["entity"]
            key = doc["chunk_id"]
            label = "已引用" if key in valid else "已送入" if key in context else "未送入"
            if "expanded_from" in hit:
                label += " · 扩展自 " + hit["expanded_from"]
            with st.expander(f"{i} · {label} · {key}"):
                st.text(doc["title"] + " · " + doc["source_url"])
                st.text(doc["text"])

    with retrieval:
        path = ["向量检索"]
        if details["route"] != "dense":
            path = ["向量 + BM25", "RRF"]
        if details["route"] == "graph":
            path.append("与图谱结果融合")
        if len(details["branches"]) > 1:
            path.append("轮流取块" if details["merge"] == "round_robin" else "跨查询融合")
        if "reranked" in details:
            path.append("重排")
        st.markdown("**" + " → ".join(path + ["组装上下文", "生成回答"]) + "**")
        if details["adaptive"]:
            reason = ("限定文档" if details["document_id"] else
                      "多个子问题" if len(details["branches"]) > 1 else "单一问题")
            st.write(f"自动路由 · {reason} → {details['route']}")
        if details["document_id"]:
            st.text("限定文档 " + details["document_id"])
        st.caption(f"查询方式 {details['rewrite']} · 仅显示实际执行的阶段。各路原始分数尺度不同。")
        for i, branch in enumerate(details["branches"], 1):
            st.text(f"Q{i}  {branch['query']}")
            rows = []
            for stage, title in STAGES.items():
                if stage not in branch:
                    continue
                rows.extend({"阶段": title, "排名": pos, "块 ID": item["id"], "分数": item["score"],
                             "正文预览": details["sources"][item["id"]]["text"][:90]}
                            for pos, item in enumerate(branch[stage], 1))
            st.caption("  ·  ".join(f"{title} {len(branch[k])} 块" for k, title in STAGES.items() if k in branch))
            if rows:
                st.dataframe(rows, hide_index=True)
            if branch.get("graph"):
                with st.expander(f"Q{i} 图谱命中实体与关系"):
                    st.json(branch["graph"])
        if details["sources"]:
            with st.expander("所有候选原文，包括未进入最终结果的块"):
                for key, source in details["sources"].items():
                    st.text(key + " · " + source["title"] + " · " + source["source_url"])
                    st.text(source["text"])

    with ranks:
        merge = {"single": "单查询截取", "round_robin": "子问题轮流取块并去重",
                 "rrf": "跨查询 RRF 融合"}[details["merge"]]
        st.write(merge + (" → 重排序 → 截取" if "reranked" in details else ""))
        if details["merge"] == "rrf" or any("rrf" in b for b in details["branches"]):
            st.caption(f"RRF 按块累加 1 / ({details['rrf_k']} + 名次)，名次从 1 开始。")
        if "reranked" in details:
            st.caption("上升位次为候选名次减去重排名次。空白表示该阶段未返回此块。")
        if rows := ranking(details, hits, trace):
            st.dataframe(rows, hide_index=True)
        else:
            st.info("本次没有候选块。")

    with cost:
        st.caption("阶段耗时以毫秒计。分支明细包含在分支检索内，并行耗时不可直接相加。")
        st.dataframe([{"阶段": title, "毫秒": round(details["ms"][key], 2)}
                      for key, title in TIMES.items() if key in details["ms"]], hide_index=True,
                     column_config={"毫秒": st.column_config.ProgressColumn(
                         "耗时 (ms)", min_value=0, max_value=max(1.0, max(details["ms"].values())),
                         format="%.2f")})
        timings = []
        if "batch_embed" in details["ms"]:
            timings.append({"查询": "批量", "向量化": round(details["ms"]["batch_embed"], 2)})
        for i, branch in enumerate(details["branches"], 1):
            names = {"embed": "向量化", **STAGES}
            timings.append({"查询": f"Q{i}", **{names[k]: round(v, 2) for k, v in branch["ms"].items()}})
        st.dataframe(timings, hide_index=True)
        usage = details["usage"]
        calls = [("查询改写", usage.get("rewrite")), ("向量化", usage["embed"])]
        calls.extend((f"Q{i} 图谱规划", branch.get("planner"))
                     for i, branch in enumerate(details["branches"], 1))
        calls.extend([("重排序", usage.get("rerank")), ("回答", trace)])
        st.caption("Token 用量按接口返回值展示。空白表示未提供该项。")
        st.dataframe([{"调用": name, "模型": u.get("model"), "输入": u.get("input_tokens"),
                       "输出": u.get("output_tokens"), "总量": u.get("tokens") if "tokens" in u else
                       (u["input_tokens"] + u["output_tokens"] if u.get("input_tokens") is not None
                        and u.get("output_tokens") is not None else None)}
                      for name, u in calls if u is not None], hide_index=True)
