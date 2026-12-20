"""Replay a saved rerank run against the same candidate pool, without API calls."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from evidencebase.evaluation.ranking import canonical_sources, source_scores, summarize


def audit(report, sources):
    k = report["top_k"]
    control = []
    missing = []
    changes = Counter()
    for case in report["cases"]:
        expected = set(case["expected_source_ids"])
        pool = case["candidate_chunks"]
        ranked = case["rerank_chunks"]
        if not set(ranked) <= set(pool):
            raise ValueError(f"{case['id']}: result outside candidate pool")
        aliases = case.get("source_aliases", {})
        before = canonical_sources((sources[key] for key in pool), aliases)
        after = set(canonical_sources((sources[key] for key in ranked[:k]), aliases))
        control.append(source_scores(before, expected, k))
        delta = len(expected & after) - len(expected.intersection(before[:k]))
        changes["gain" if delta > 0 else "loss" if delta < 0 else "same"] += 1
        if expected - after:
            missing.append({
                "id": case["id"],
                "absent_from_pool": sorted(expected.difference(before)),
                "dropped_by_rerank": sorted(expected.intersection(before) - after),
            })
    return {
        "pool_prefix": summarize(control),
        "source_count_change": dict(changes),
        "incomplete": missing,
    }


if __name__ == "__main__":
    run, chunks, output = map(Path, sys.argv[1:])
    report = json.loads(run.read_text("utf8"))
    data = chunks.read_bytes()
    if hashlib.sha256(data).hexdigest() != report["config"]["chunks_sha256"]:
        raise ValueError("Chunk snapshot mismatch")
    sources = {row["chunk_id"]: row["document_id"] for row in map(json.loads, data.splitlines())}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(audit(report, sources), indent=2), "utf8")
