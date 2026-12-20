"""Request-local timings and ranked snapshots. Each parallel query owns one branch."""
from time import perf_counter


def timed(record, name, func, *args, **kwargs):
    if record is None:
        return func(*args, **kwargs)
    start = perf_counter()
    value = func(*args, **kwargs)
    record.setdefault("ms", {})[name] = (perf_counter() - start) * 1000
    return value


def ranked(record, name, func, *args, **kwargs):
    hits = timed(record, name, func, *args, **kwargs)
    if record is not None:
        record[name] = hits
    return hits


def summarize(details):
    # Normalize after parallel searches finish. Store candidate bodies only once.
    sources = {}
    for record in [*details["branches"], details]:
        for stage in ("dense", "bm25", "rrf", "graph", "graph_rrf", "candidates", "reranked"):
            if stage not in record:
                continue
            rows = []
            for hit in record[stage]:
                entity = hit["entity"]
                key = entity["chunk_id"]
                sources.setdefault(key, {k: entity[k] for k in ("title", "source_url", "text")})
                score = hit.get("rerank_score", hit.get("fusion_score", hit.get("score", hit.get("distance"))))
                row = {"id": key, "score": score}
                if stage == "graph":
                    row.update(graph_entities=hit.get("graph_entities", []),
                               graph_relations=hit.get("graph_relations", []))
                rows.append(row)
            record[stage] = rows
    details["sources"] = sources
