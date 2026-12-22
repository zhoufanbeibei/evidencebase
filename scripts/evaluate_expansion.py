"""Paired context replay using frozen Adaptive child ranks."""
import json
from hashlib import sha256
from pathlib import Path
from statistics import mean

from evidencebase.context import compact_context
from evidencebase.evaluation.comparison import load_group, read_report
from evidencebase.evaluation.ranking import evidence_scores
from evidencebase.evaluation.retrieval_eval import validate_labels
from evidencebase.expansion import balanced_context, expand
from evidencebase.ingestion.pipeline import load_chunks

MODES = ("original", "neighbor", "parent", "balanced", "neighbor_balanced", "parent_balanced")
BUDGET = 4096


def compare(rows, ranks):
    path = Path("data/chunks/engineering.jsonl")
    if sha256(path.read_bytes()).hexdigest() != read_report("release/reviewed_freeze")["chunks_sha256"]:
        raise ValueError("Corpus drift")
    corpus = load_chunks(path)
    validate_labels(rows, corpus)
    chunks = {r["chunk_id"]: r for r in corpus}
    result = {}
    for mode in MODES:
        cases = []
        for q in rows:
            children = [{"entity": chunks[k]} for k in ranks[q["id"]]]
            hits = children
            if mode not in ("original", "balanced"):
                hits = expand(children, corpus, mode.split("_")[0])
            if mode.endswith("balanced"):
                text, ids = balanced_context(q["question"], hits, BUDGET, len(children))
            else:
                text, ids = compact_context(hits, BUDGET)
            body = "\n".join(block.partition("\ntext: ")[2] for block in text.split("\n\n---\n\n"))
            cases.append(dict(id=q["id"], context=ids, size=len(text.encode()),
                              block_recall=evidence_scores(ids, q, len(ids))["recall_at_k"],
                              matches=[p in body for p in q["answer_points"]]))
        result[mode] = dict(cases=cases, mean_bytes=mean(c["size"] for c in cases),
                            block_recall=mean(c["block_recall"] for c in cases),
                            phrase_recall=mean(mean(c["matches"]) for c in cases),
                            complete=sum(all(c["matches"]) for c in cases))
    return result


if __name__ == "__main__":
    questions, runs, _ = load_group("reviewed")
    print(json.dumps(compare(list(questions.values()), runs["Adaptive"]["chunks"]), indent=2))