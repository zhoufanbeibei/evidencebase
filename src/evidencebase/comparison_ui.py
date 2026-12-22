"""Browse recorded experiments without touching a live index."""
from collections import Counter

import streamlit as st

from evidencebase.evaluation.comparison import GROUPS, context_rows, load_group, read_report, source_id
from evidencebase.evaluation.ranking import evidence_scores, missing_evidence, summarize


def metrics(name, scores):
    m = summarize(scores)
    return {"方案": name, "题数": m["scored"], "Hit@5": m["hit_at_k"], "Recall@5": m["recall_at_k"],
            "Precision@5": m["precision_at_k"], "全部找齐": sum(s["all_sources"] for s in scores), "MRR": m["mrr"], "nDCG@5": m["ndcg_at_k"]}


def retrieval(questions, runs, group):
    names = list(runs)
    left, right = st.columns(2)
    base = left.selectbox("基线", names, index=names.index("decompose · Rerank") if group != "legacy" else 0)
    target = right.selectbox("对照方案", [n for n in names if n != base], index=len(names) - 2)
    a, b = runs[base], runs[target]
    cols = st.columns(5)
    cols[0].metric("可回答题", str(len(questions)))
    for col, key, label in zip(cols[1:], ("hit_at_k", "recall_at_k", "mrr", "ndcg_at_k"),
                               ("Hit@5", "Recall@5", "MRR", "nDCG@5")):
        value = b["metrics"][key]
        delta = value - a["metrics"][key]
        col.metric(label, f"{value:.2%}" if key in ("hit_at_k", "recall_at_k") else f"{value:.4f}",
                   f"{delta * 100:+.2f} 个百分点" if key in ("hit_at_k", "recall_at_k") else f"{delta:+.4f}")
    st.caption(f"对照方案减去基线 · {target} 对比 {base} · 每题按来源去重，重复块仍占排名。")
    st.dataframe([metrics(name, list(run["scores"].values())) for name, run in runs.items()],
                 hide_index=True, column_config={
                     k: st.column_config.ProgressColumn(k, min_value=0, max_value=1, format="%.4f")
                     for k in ("Hit@5", "Recall@5", "MRR", "nDCG@5")})
    st.caption("Hit@5 衡量至少命中一个来源的题目比例，Recall@5 为每题命中来源比例的均值。"
               "MRR 取首个正确来源排名倒数的均值，nDCG@5 按排名折损并归一化。")
    if group in ("reviewed", "holdout"):
        with st.expander("精确证据块对照"):
            evidence = []
            for name, run in runs.items():
                scores = [evidence_scores(run["chunks"][key], q) for key, q in questions.items()]
                evidence.append(metrics(name, scores))
            st.dataframe(evidence, hide_index=True)
            st.caption("只计标注块及明确列出的等价块，同一目标只计一次。Precision@5 分母固定为 5。")
    st.subheader("分题型与失败定位")
    kinds = sorted({q["question_type"] for q in questions.values()})
    rows = []
    for kind in kinds:
        ids = [k for k, q in questions.items() if q["question_type"] == kind]
        x, y = [metrics(n, [runs[n]["scores"][k] for k in ids]) for n in (base, target)]
        rows.append({"题型": kind, "题数": len(ids), "基线召回": x["Recall@5"], "方案召回": y["Recall@5"],
                     "变化（百分点）": round(100 * (y["Recall@5"] - x["Recall@5"]), 2),
                     "基线找齐": x["全部找齐"], "方案找齐": y["全部找齐"]})
    st.dataframe(rows, hide_index=True)
    left, right = st.columns(2)
    kind = left.selectbox("题型", ["全部", *kinds])
    subsets = {"未找齐": [], "完全未命中": [], "召回退步": [], "召回提升": [], "首个命中降位": [], "全部": []}
    for key, question in questions.items():
        if kind != "全部" and question["question_type"] != kind:
            continue
        old, new = a["scores"][key], b["scores"][key]
        subsets["全部"].append(key)
        if not new["all_sources"]:
            subsets["未找齐"].append(key)
        if not new["hit_at_k"]:
            subsets["完全未命中"].append(key)
        if new["recall_at_k"] != old["recall_at_k"]:
            subsets["召回退步" if new["recall_at_k"] < old["recall_at_k"] else "召回提升"].append(key)
        if new["reciprocal_rank"] < old["reciprocal_rank"]:
            subsets["首个命中降位"].append(key)
    mode = right.selectbox("筛选对照方案", list(subsets), format_func=lambda x: f"{x} · {len(subsets[x])} 题")
    if not subsets[mode]:
        st.info("当前筛选没有匹配题目。")
        return
    key = st.selectbox("逐题对照", subsets[mode])
    q = questions[key]
    st.write(q["question"])
    st.text("标注来源  " + "、".join(q["expected_source_ids"]))
    if q.get("alternatives"):
        st.json(q["alternatives"])
    for col, name in zip(st.columns(2), (base, target)):
        score = runs[name]["scores"][key]
        col.markdown(f"**{name}** · 召回 {score['recall_at_k']:.0%} · RR {score['reciprocal_rank']:.3f}")
        seen = set()
        blocks = []
        for i, chunk in enumerate(runs[name]["chunks"][key], 1):
            source = source_id(chunk, q)
            label = "未标注" if source not in q["expected_source_ids"] else "重复" if source in seen else "命中"
            seen.add(source)
            blocks.append({"名次": i, "来源": label, "块 ID": chunk})
        col.dataframe(blocks, hide_index=True)
        if group in ("reviewed", "holdout"):
            exact = evidence_scores(runs[name]["chunks"][key], q)
            col.caption(f"证据块召回 {exact['recall_at_k']:.0%} · 缺失 " + ("、".join(missing_evidence(runs[name]["chunks"][key], q)) or "无"))
        missing = [s for s in q["expected_source_ids"] if s not in seen]
        col.caption("未找到 " + "、".join(missing) if missing else "已找齐标注来源")


def usage(reports):
    rows = []
    for name, report in reports.items():
        if "mean_ms" in report:
            continue
        times = report["latency_ms"]
        tokens = report.get("usage", {})
        rows.append({"报告": name, "向量 Token": tokens.get("embedding_tokens"),
                     "重排 Token": tokens.get("rerank_tokens"), "向量整批 ms": times.get("embedding_batch_total"),
                     "Dense 均值 ms": times["dense_mean"], "Hybrid 增量 ms": times["hybrid_mean"],
                     "重排均值 ms": times.get("rerank_mean"), "重排 P95 ms": times.get("rerank_p95")})
    st.dataframe(rows, hide_index=True)
    st.caption("整组题集的 Token 用量。空白表示未记录或未执行。Dense 不含向量化，Hybrid 只计额外关键词与融合，重排含候选构建。")
    for name, d in reports.items():
        if not name.endswith("_adaptive"):
            continue
        full = reports[name.replace("_adaptive", "_decompose")]["usage"]["rerank_tokens"]
        a, b, c = st.columns(3)
        a.metric("Adaptive 重排次数", f"{d['rerank_calls']} / {len(d['cases'])}")
        b.metric("重排 Token", f"{d['rerank_tokens']:,}", f"{d['rerank_tokens']/full - 1:.2%}", delta_color="inverse")
        c.metric("按题检索均值", f"{d['mean_ms']:.1f} ms")
        st.caption(f"固定对比 decompose 全量重排（{full:,} Token）。Adaptive 向量化 {d['embedding_tokens']:,} Token。"
                   "按题检索含向量化与路由，不能与上表相减计算加速比。均不含答案生成。")


def answers(questions, config):
    report = read_report("answer_eval/phase31_context")
    if report["config"] != config:
        raise ValueError("答案实验与开发集快照不一致。")
    cases = report["cases"]
    rows = context_rows(cases)
    st.caption("独立的 7 题正例抽查 · 固定 Adaptive 前五块 · qwen4-max 生成及同模型评审，满分 5。")
    st.dataframe([{"预算": str(r["budget"] or "完整"), "输入 Token": r["input"], "输出 Token": r["output"],
                   "命中要点": f"{r['matched']}/{r['points']}", "相关性": r["relevance"], "完整性": r["completeness"],
                   "忠实度": r["faithfulness"], "引用准确性": r["citation_accuracy"],
                   "越界回答": r["outside"], "生成估价（元）": r["cost"]} for r in rows], hide_index=True)
    st.caption("预算按 UTF-8 字节计。沿用报告的生成估价，不含评审、检索与优惠。无越界 ID 不保证引用支持断言。")
    key = st.selectbox("查看同题回答", sorted({c["id"] for c in cases}))
    st.write(questions[key]["question"])
    for c in cases:
        if c["id"] == key:
            with st.expander(f"{c['budget'] or '完整'} · 要点 {sum(c['matched'])}/{len(c['matched'])}"):
                st.text(c["answer"])
                st.text(c["judge"]["reason"])
                st.json(c["usage"])


def refusal():
    report = read_report("answer_eval/refusal_probe")
    cases = report["cases"]
    counts = Counter((bool(c["expected_source_ids"]), c["refusal_detected"]) for c in cases)
    for col, positive, label in zip(st.columns(2), (False, True), ("不可回答题检出拒答", "可回答题疑似误拒")):
        col.metric(label, f"{counts[positive, True]} / {counts[positive, True] + counts[positive, False]}")
    st.caption("独立的 Hybrid 抽查 · 前 120 字规则曾根据本批回答调整，部分拒答仍需人工判断。此处不计入检索得分。")
    idx = st.selectbox("查看拒答样本", range(len(cases)), format_func=lambda i: cases[i]["id"])
    case = cases[idx]
    st.write(case["question"])
    st.text("可回答" if case["expected_source_ids"] else "不可回答")
    st.text("检出拒答措辞" if case["refusal_detected"] else "未检出拒答措辞")
    st.text(case["answer"])


def panel():
    options = {
        "工程开发集 v2 · 140 题": ("dev", "审核前基线，排除 20 道拒答题。"),
        "审核开发集 v3 · 167 题": ("reviewed", "拆分 27 道并列题，排除 20 道拒答题。请在同一版本内比较。"),
        "保留测试集 · 35 题": ("holdout", "冻结策略后评估。另有 5 道拒答题，不进入检索指标。"),
        "历史回归 · 30 题": ("legacy", "与扩展库分开统计。"),
    }
    label = st.selectbox("评估题集", list(options), key="eval_group")
    group, note = options[label]
    questions, runs, reports = load_group(group)
    st.caption("只读历史实验 · 不使用当前个人库，不调用模型。" + note)
    sections = ["检索对照", "耗时与用量", "复现条件"]
    if group == "dev":
        sections += ["答案与引用", "拒答抽查"]
    tab = st.segmented_control("分析内容", sections, default=sections[0], required=True)
    config = next(iter(reports.values()))["config"]
    if tab == "检索对照":
        retrieval(questions, runs, group)
    elif tab == "耗时与用量":
        usage(reports)
    elif tab == "答案与引用":
        answers(questions, config)
    elif tab == "拒答抽查":
        refusal()
    else:
        st.text(f"data/eval/{GROUPS[group][0]}.jsonl")
        st.json(config)
        st.caption("已核对题集哈希、报告间语料哈希与题序，并从块 ID 复算来源指标。未校验当前在线索引。")
        for name, report in reports.items():
            rank = report.get("rerank", {})
            st.text(f"experiments/ranking/{name}.json · Top-{report['top_k']} · RRF {report['rrf_k']}"
                    f" · 重排 {rank.get('model', report.get('reranker', '无'))}"
                    f" · 候选 {rank.get('candidate_limit', report.get('candidate_limit', '—'))}")
        if group == "dev":
            st.text("experiments/answer_eval/phase31_context.json · experiments/answer_eval/refusal_probe.json")
        st.code("python -m pytest tests/test_comparison.py -q")
