from math import log2
from statistics import mean


def canonical_sources(ids, aliases):
    return [aliases.get(key, key) for key in ids]


def source_scores(ids, expected, k):
    """Score first occurrences at original chunk ranks. Empty labels need refusal evaluation."""
    if not expected:
        return None
    seen = set()
    ranks = []
    for rank, source in enumerate(ids[:k], 1):
        if source in expected and source not in seen:
            seen.add(source)
            ranks.append(rank)
    ideal = sum(1 / log2(i + 2) for i in range(min(k, len(expected))))
    return {
        "hit_at_k": int(bool(ranks)),
        "recall_at_k": len(seen) / len(expected),
        "precision_at_k": len(seen) / k,
        "reciprocal_rank": 1 / ranks[0] if ranks else 0,
        "ndcg_at_k": sum(1 / log2(i + 1) for i in ranks) / ideal,
        "all_sources": int(seen == expected),
    }


def summarize(rows):
    valid = [row for row in rows if row is not None]
    if not valid:
        return {"scored": 0}
    metrics = {key: mean(row[key] for row in valid) for key in valid[0]}
    metrics["mrr"] = metrics.pop("reciprocal_rank")
    return {"scored": len(valid), **metrics}


def cover(ranked, branches, limit):
    """Keep the first candidate of each branch when the budget allows."""
    present = {hit["chunk_id"] for hit in ranked}
    required = {branch[0]["chunk_id"] for branch in branches if branch} & present
    if len(required) > limit:
        return ranked[:limit]
    keep = set(required)
    for hit in ranked:
        if len(keep) >= limit:
            break
        keep.add(hit["chunk_id"])
    return [hit for hit in ranked if hit["chunk_id"] in keep]


def evidence_ranks(ids, question, k=5):
    """Count only labeled blocks, accepting equivalent evidence once per target."""
    targets = dict(zip(question["expected_source_ids"], question["evidence_chunk_ids"], strict=True))
    aliases = {chunk: targets[doc] for doc, chunks in question.get("alternatives", {}).items()
               for chunk in chunks}
    ranked = canonical_sources(ids[:k], aliases)
    return ranked, list(targets.values())


def evidence_scores(ids, question, k=5):
    ranked, targets = evidence_ranks(ids, question, k)
    return source_scores(ranked, set(targets), k)


def missing_evidence(ids, question, k=5):
    ranked, targets = evidence_ranks(ids, question, k)
    return [key for key in targets if key not in ranked]
