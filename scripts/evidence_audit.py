"""Replay saved rankings, citations and context budgets without model calls."""
import json
from hashlib import sha256
from pathlib import Path

from evidencebase.context import compact_context, extract_citation_ids
from evidencebase.evaluation.comparison import load_group, read_report
from evidencebase.evaluation.ranking import missing_evidence, evidence_scores, summarize


def audit():
    metrics = {}
    for group in ("reviewed", "holdout"):
        questions, runs, _ = load_group(group)
        metrics[group] = {
            name: summarize([evidence_scores(run["chunks"][key], q) for key, q in questions.items()])
            for name, run in runs.items()
        }
    answers = read_report("answer_eval/holdout_answers")
    raw = Path("data/chunks/engineering.jsonl").read_bytes()
    if sha256(raw).hexdigest() != answers["config"]["chunks_sha256"]:
        raise ValueError("Engineering corpus does not match frozen answers")
    chunks = {c["chunk_id"]: c for c in map(json.loads, raw.splitlines())}
    cases = []
    for case in answers["cases"]:
        key = case["id"]
        usage = case["usage"]
        cited = extract_citation_ids(case["answer"])
        row = dict(id=key, cited=cited, outside=sorted(set(cited) - set(usage["context_ids"])),
                   removed=sorted(set(usage["cited_ids"]) - set(cited)),
                   refusal_signal=case["refusal_detected"])
        cases.append(row)
        if key not in questions:
            continue
        q = questions[key]
        hits = [{"entity": chunks[k]} for k in case["retrieved"]]
        row["missing"] = missing_evidence(case["retrieved"], q)
        row["answer_matches"] = case["matched"]
        row["absent_phrases"] = {}
        for budget in (None, 3000, 4096, 6144):
            if budget is None:
                text = "\n".join(h["entity"]["text"] for h in hits)
            else:
                text, ids = compact_context(hits, budget)
                if budget == answers["budget"] and (
                    ids != usage["context_ids"] or len(text.encode()) != usage["context_bytes"]
                ):
                    raise ValueError(f"Context drift: {key}")
            row["absent_phrases"][str(budget or "full")] = [
                point for point in q["answer_points"] if point not in text
            ]
    return dict(metrics=metrics, cases=cases)


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))