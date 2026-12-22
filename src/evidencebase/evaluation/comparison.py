"""Offline replay of the versioned evaluation artifacts, with no inference calls."""
import json
from hashlib import sha256
from pathlib import Path
from statistics import mean

from evidencebase.evaluation.ranking import source_scores, summarize


GROUPS = {
    "dev": ("engineering_dev_v2", ("engineering_v2", "phase31_auto", "phase31_decompose", "phase31_adaptive")),
    "reviewed": ("engineering_dev_v3", ("dev_original", "dev_decompose", "dev_adaptive")),
    "holdout": ("engineering_test", ("test_original", "test_decompose", "test_adaptive")),
    "legacy": ("questions", ("regression", "auto")),
}


def read_report(path):
    return json.loads(Path("experiments", path + ".json").read_text(encoding="utf8"))


def source_id(chunk, question):
    source = chunk.rsplit("-", 1)[0]
    for doc, alternatives in question.get("alternatives", {}).items():
        if any(c.rsplit("-", 1)[0] == source for c in alternatives):
            return doc
    return source


def load_group(group):
    name, files = GROUPS[group]
    raw = Path("data/eval", name + ".jsonl").read_bytes()
    labels = [json.loads(line) for line in raw.splitlines() if line.strip()]
    questions = {q["id"]: q for q in labels if q["expected_source_ids"]}
    reports = {f: read_report("ranking/" + f) for f in files}
    first = reports[files[0]]
    config = first["config"]
    if config["questions_sha256"] not in {sha256(raw).hexdigest(),
                                         sha256(raw.replace(b"\r\n", b"\n")).hexdigest()}:
        raise ValueError("题集哈希不符，已停止对照。")
    runs = {}
    for file, report in reports.items():
        if (report["config"] != config or report["top_k"] != 5 or report["rrf_k"] != first["rrf_k"]
                or [c["id"] for c in report["cases"]] != list(questions)):
            raise ValueError(f"{file} 的题序、语料、模型或检索参数不一致。")
        adaptive = file.endswith("_adaptive")
        if group != "legacy":
            rank = first["rerank"]
            model = report["reranker"] if adaptive else report["rerank"]["model"]
            limit = report["candidate_limit"] if adaptive else report["rerank"]["candidate_limit"]
            if model != rank["model"] or limit != rank["candidate_limit"]:
                raise ValueError(f"{file} 的重排模型或候选数量不同。")
        methods = ["adaptive"] if adaptive else [m for m in ("dense", "hybrid", "rerank") if m in report]
        for method in methods:
            scores, chunks = {}, {}
            for case in report["cases"]:
                key = case["id"]
                q = questions[key]
                expected = set(q["expected_source_ids"])
                if not adaptive and (expected != set(case["expected_source_ids"])
                                     or q["question_type"] != case["question_type"]):
                    raise ValueError(f"{file} {key} 标注不一致。")
                chunks[key] = case[method + "_chunks"]
                ids = [source_id(c, q) for c in chunks[key]]
                scores[key] = source_scores(ids, expected, report["top_k"])
                if scores[key] != case[method if adaptive else method + "_scores"]:
                    raise ValueError(f"{file} {key} 逐题分数不符。")
            metrics = report["scores"][method] if adaptive else report[method]["source_metrics"]
            if summarize(list(scores.values())) != metrics:
                raise ValueError(f"{file} 汇总分数不符。")
            title = "Adaptive" if adaptive else f"{report['rewrite']['strategy']} · {method.title()}"
            runs[title] = dict(scores=scores, chunks=chunks, metrics=metrics, file=file)
    return questions, runs, reports


def context_rows(cases):
    rows = []
    ids = {c["id"] for c in cases}
    if len(cases) != 3 * len(ids):
        raise ValueError("上下文实验样本未配对。")
    for budget in (None, 3000, 4096):
        group = [c for c in cases if c["budget"] == budget]
        if not ids or len(group) != len(ids) or {c["id"] for c in group} != ids:
            raise ValueError("上下文实验样本未配对。")
        usage = [c["usage"] for c in group]
        rows.append(dict(
            budget=budget, count=len(group),
            input=sum(u["input_tokens"] for u in usage), output=sum(u["output_tokens"] for u in usage),
            cost=sum(u["estimated_cny"] for u in usage) if all(u.get("estimated_cny") is not None for u in usage) else None,
            matched=sum(sum(c["matched"]) for c in group), points=sum(len(c["matched"]) for c in group),
            outside=sum(bool(u["outside_context"]) for u in usage),
            **{k: mean(c["judge"][k] for c in group)
               for k in ("relevance", "faithfulness", "completeness", "citation_accuracy")},
        ))
    return rows
