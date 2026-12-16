from __future__ import annotations


def rrf_fuse(
    result_lists: list[list[dict]],
    limit: int = 5,
    rrf_k: int = 60,
) -> list[dict]:
    fused: dict[str, dict] = {}
    for results in result_lists:
        for rank, result in enumerate(results, start=1):
            chunk_id = result["chunk_id"]
            entry = fused.setdefault(
                chunk_id,
                {
                    "chunk_id": chunk_id,
                    "entity": result["entity"],
                    "fusion_score": 0.0,
                },
            )
            entry["fusion_score"] += 1 / (rrf_k + rank)

    return sorted(
        fused.values(),
        key=lambda item: item["fusion_score"],
        reverse=True,
    )[:limit]
