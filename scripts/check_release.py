"""Offline release checks. No API keys, active index or held-out model run."""
import json
import re
from hashlib import sha256
from pathlib import Path

from evidencebase.evaluation.answer_eval import fact_matches, refusal_metrics
from evidencebase.context import extract_citation_ids
from evidencebase.evaluation.ranking import evidence_scores, summarize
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
    audit = read_report('release/evidence_audit')
    count = 0
    for split, group in (("dev", "reviewed"), ("test", "holdout")):
        questions, runs, reports = load_group(group)
        for name, run in runs.items():
            scores = [evidence_scores(run["chunks"][k], q) for k, q in questions.items()]
            require(summarize(scores) == audit["metrics"][group][name], "Evidence metrics")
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
    raw = Path("experiments/answer_eval/holdout_answers.json").read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == "ef3d12a63628d62e202afd4a05593fcaec59a0ccbae729ecb278bda1077d9ebf",
            "Frozen answers changed")
    answers = json.loads(raw)
    labels = [json.loads(s) for s in Path("data/eval/engineering_test.jsonl").read_text("utf8").splitlines()]
    require(answers["config"] == config and answers["budget"] == policy["context_bytes"], "Answer snapshot")
    for q, case, replay in zip(labels, answers["cases"], audit["cases"], strict=True):
        usage = case["usage"]
        require(q["id"] == case["id"] and q["expected_source_ids"] == case["expected_source_ids"], "Label")
        if q["expected_source_ids"]:
            require(case["retrieved"] == runs["Adaptive"]["chunks"][q["id"]], "Replayed rank")
        require(usage["model"] in (policy["chat"], policy["fallback"]) and
                usage["context_bytes"] <= answers["budget"] and
                set(usage["context_ids"]) <= set(case["retrieved"]), "Context")
        cited = extract_citation_ids(case["answer"])
        require(replay["id"] == q["id"] and replay["cited"] == cited and
                replay["removed"] == sorted(set(usage["cited_ids"]) - set(cited)) and
                replay["outside"] == sorted(set(cited) - set(usage["context_ids"])), "Replayed citations")
        require(sorted(set(usage["cited_ids"]) - set(usage["context_ids"])) == usage["outside_context"], "Citations")
        require(case["matched"] == fact_matches(case["answer"], q), "Fact scoring")
    require(refusal_metrics(answers["cases"]) == answers["refusal"], "Refusal scoring")
    return count


def check_expansion():
    from statistics import mean
    from evaluate_expansion import MODES, BUDGET

    policy = read_report("release/phase35_freeze")
    report = read_report("release/phase35")
    path = Path("data/eval/phase35_blind.jsonl")
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == policy["blind_sha256"] and BUDGET == policy["budget"], "Phase 35 drift")
    blind = {q["id"]: q for q in map(json.loads, raw.splitlines())}
    require(len(blind) == len(sources(path)) == 25, "Blind cohort")
    for name in ("engineering_dev_v3", "engineering_test", "questions"):
        require(not sources(path) & sources(f"data/eval/{name}.jsonl"), "Phase 35 shared label")
    paired = report["blind"]
    require(set(paired["ranks"]) == set(blind), "Blind ranks")
    for questions, results in [(load_group("reviewed")[0], report["dev"]), (blind, paired["results"])]:
        require(set(results) == set(MODES), "Missing ablation")
        for result in results.values():
            cases = result["cases"]
            for key, case in zip(questions, cases, strict=True):
                ids = case["context"]
                q = questions[key]
                require(key == case["id"] and 0 < case["size"] <= BUDGET and len(ids) == len(set(ids))
                        and len(case["matches"]) == len(q["answer_points"])
                        and evidence_scores(ids, q, len(ids))["recall_at_k"] == case["block_recall"], key)
            require(result["phrase_recall"] == mean(mean(c["matches"]) for c in cases)
                    and result["block_recall"] == mean(c["block_recall"] for c in cases)
                    and result["mean_bytes"] == mean(c["size"] for c in cases)
                    and result["complete"] == sum(all(c["matches"]) for c in cases), "Expansion summary")
    for mode in (policy["baseline"], policy["candidate"]):
        answers = [a for a in paired["answers"] if a["mode"] == mode]
        for a, c in zip(answers, paired["results"][mode]["cases"], strict=True):
            point = blind[a["id"]]["answer_points"][0]
            require(a["id"] == c["id"] and a["match"] == (point.casefold() in a["answer"].casefold())
                    and a["outside"] == sorted(set(extract_citation_ids(a["answer"])) - set(c["context"])),
                    "Blind answers")
    return len(paired["answers"])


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
    for file in ("README.md", "docs/RUNBOOK.md", "docs/HANDOVER.md", "docs/REVIEWED.md", "docs/PHASE34.md", "docs/PHASE35.md"):
        for path in re.findall(r"\]\(([^)]+)\)", Path(file).read_text("utf8")):
            if "://" not in path:
                require((Path(file).parent / path.split("#")[0]).is_file(), f"Missing link in {file}: {path}")
    return {
        "expansion_answers": check_expansion(),
        "reviewed_pairs": check_reviewed(),
        "retrieval_pairs": len(legacy) * len(old_runs) + len(questions) * len(runs),
        "adaptive": runs["Adaptive"]["metrics"],
        "rerank_token_reduction": 1 - adaptive["rerank_tokens"] / full["usage"]["rerank_tokens"],
        "context": context_rows(answer["cases"]),
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
