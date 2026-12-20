from concurrent.futures import ThreadPoolExecutor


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


def search_branches(search, items, rewrite):
    if rewrite != "decompose" or len(items) < 2:
        return list(map(search, items))
    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(search, items))


def fuse_queries(result_lists, limit, rrf_k, rewrite):
    if len(result_lists) == 1:
        return result_lists[0][:limit]
    if rewrite != "decompose":
        return rrf_fuse(result_lists, limit=limit, rrf_k=rrf_k)

    # Give each subquestion a turn, skipping already selected chunks.
    branches = [iter(rows) for rows in result_lists]
    selected = {}
    while len(selected) < limit:
        count = len(selected)
        for branch in branches:
            for hit in branch:
                if hit["chunk_id"] not in selected:
                    selected[hit["chunk_id"]] = hit
                    break
            if len(selected) == limit:
                break
        if len(selected) == count:
            break
    return list(selected.values())
