"""Offline release checks. No API keys, active index or held-out model run."""
import json
import re
from pathlib import Path

from evidencebase.evaluation.answer_eval import fact_matches, refusal_metrics
from evidencebase.context import extract_citation_ids
from evidencebase.evaluation.comparison import context_rows, load_group, read_report


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sources(file):
    rows = [json.loads(line) for line in Path(file).read_text("utf8").splitlines() if line.strip()]
    ids = {s for q in rows for s in q["expected_source_ids"]}
    ids.update(chunk.rsplit("-", 1)[0] for q in rows for alts in q.get("alternatives", {}).values()
               for chunk in alts)
    return ids


def check_reviewed():
    policy = read_report("release/reviewed_freeze")
    require(sources("data/eval/engineering_dev_v3.jsonl").isdisjoint(
        sources("data/eval/engineering_test.jsonl")), "Shared v3 source")
    count = 0
    for split, group in (("dev", "reviewed"), ("test", "holdout")):
        questions, runs, reports = load_group(group)
        count += len(questions) * len(runs)
        adaptive = reports[split + "_adaptive"]
        config = adaptive["config"]
        require(config["questions_sha256"] == policy[split + "_sha256"] and
                config["chunks_sha256"] == policy["chunks_sha256"] and
                config["embedding"] == policy["embedding"], "Frozen corpus mismatch")
        for key in ("reranker", "candidate_limit", "top_k", "rrf_k"):
            require(adaptive[key] == policy[key], f"Frozen {key} mismatch")
        for name, report in reports.items():
            tokens = report["rerank_tokens"] if name.endswith("_adaptive") else report["usage"]["rerank_tokens"]
            require(tokens == sum(c["rerank_tokens"] for c in report["cases"]), "Unexpected token sum")
        require(adaptive["rerank_calls"] == sum(c["route"] == "rerank" for c in adaptive["cases"]),
                "Adaptive count mismatch")
    answers = read_report("answer_eval/holdout_answers")
    labels = [json.loads(s) for s in Path("data/eval/engineering_test.jsonl").read_text("utf8").splitlines()]
    require(answers["config"] == config and answers["budget"] == policy["context_bytes"], "Answer snapshot")
    for q, case in zip(labels, answers["cases"], strict=True):
        usage = case["usage"]
        require(q["id"] == case["id"] and q["expected_source_ids"] == case["expected_source_ids"], "Label")
        if q["expected_source_ids"]:
            require(case["retrieved"] == runs["Adaptive"]["chunks"][q["id"]], "Replayed rank")
        require(usage["model"] in (policy["chat"], policy["fallback"]) and
                usage["context_bytes"] <= answers["budget"] and
                set(usage["context_ids"]) <= set(case["retrieved"]), "Context")
        cited = extract_citation_ids(case["answer"])
        require(cited == usage["cited_ids"] and
                sorted(set(cited) - set(usage["context_ids"])) == usage["outside_context"], "Citations")
        require(case["matched"] == fact_matches(case["answer"], q), "Fact scoring")
    require(refusal_metrics(answers["cases"]) == answers["refusal"], "Refusal scoring")
    return count


def check():
    dev = sources("data/eval/engineering_dev_v2.jsonl")
    require(dev.isdisjoint(sources("data/eval/engineering_test.jsonl")), "Shared evaluation source")
    legacy, old_runs, baseline = load_group("legacy")
    fresh = read_report("release/phase334")["regression"]
    saved = baseline["regression"]
    require(fresh["question_count"] == len(legacy), "Regression size mismatch")
    for method in ("dense", "hybrid"):
        key = method + "_chunks"
        require([(c["id"], c[key]) for c in fresh["cases"]] ==
                [(c["id"], c[key]) for c in saved["cases"]], "Regression ranking mismatch")
        require(fresh[method] == saved[method]["source_metrics"], "Regression metrics mismatch")
    questions, runs, reports = load_group("dev")
    full = reports["phase31_decompose"]
    adaptive = reports["phase31_adaptive"]
    for report, tokens in ((full, full["usage"]["rerank_tokens"]), (adaptive, adaptive["rerank_tokens"])):
        require(tokens == sum(c["rerank_tokens"] for c in report["cases"]), "Rerank token mismatch")
    require(sum(c["route"] == "rerank" for c in adaptive["cases"]) == adaptive["rerank_calls"],
            "Route count mismatch")
    answer = read_report("answer_eval/phase31_context")
    require(answer["config"] == adaptive["config"], "Answer snapshot mismatch")
    for case in answer["cases"]:
        usage = case["usage"]
        ids = usage["context_ids"]
        require(set(ids) <= set(runs["Adaptive"]["chunks"][case["id"]]), "Unknown context block")
        require(set(usage["cited_ids"]) - set(ids) == set(usage["outside_context"]), "Citation mismatch")
    for file in ("README.md", "docs/RUNBOOK.md", "docs/HANDOVER.md", "docs/REVIEWED.md"):
        for path in re.findall(r"\]\(([^)]+)\)", Path(file).read_text("utf8")):
            if "://" not in path:
                require((Path(file).parent / path.split("#")[0]).is_file(), f"Missing link in {file}: {path}")
    return {
        "reviewed_pairs": check_reviewed(),
        "retrieval_pairs": len(legacy) * len(old_runs) + len(questions) * len(runs),
        "adaptive": runs["Adaptive"]["metrics"],
        "rerank_token_reduction": 1 - adaptive["rerank_tokens"] / full["usage"]["rerank_tokens"],
        "context": context_rows(answer["cases"]),
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
