"""Smoke-test the running /ask API against the initial corpus using real model calls."""
import json
from pathlib import Path
import sys

import requests


def check(strategy, question, rewrite):
    payload = dict(question=question, strategy=strategy, rewrite=rewrite, details=True,
                   limit=3, candidate_limit=6, context_bytes=1800)
    response = requests.post("http://127.0.0.1:8001/ask", json=payload, timeout=180)
    response.raise_for_status()
    body = response.json()
    d, g = body["details"], body["generation"]
    assert [b["query"] for b in d["branches"]] == body["retrieval_queries"]
    assert len(d["context"].encode()) == g["context_bytes"] <= payload["context_bytes"]
    assert g["context_ids"] and set(g["context_ids"]) <= set(body["citations"])
    assert all(f"chunk_id: {key}" in d["context"] for key in g["context_ids"])
    assert set(g["outside_context"]) == set(g["cited_ids"]) - set(g["context_ids"])
    for branch in d["branches"]:
        assert branch["dense"] and branch["dense"][0]["score"] is not None
        assert ("bm25" in branch) == (strategy != "dense")
        if "rrf" in branch:
            for row in branch["rrf"]:
                expected = sum(1 / (d["rrf_k"] + rank) for stage in ("dense", "bm25")
                               for rank, item in enumerate(branch[stage], 1) if item["id"] == row["id"])
                assert abs(row["score"] - expected) < 1e-8
    assert ("reranked" in d) == (strategy in ("adaptive", "rerank"))
    assert [row["id"] for row in d.get("reranked", d["candidates"])[:3]] == body["citations"]
    if strategy == "graph":
        assert d["branches"][0]["graph"] and "graph_rrf" in d["branches"][0]
    return dict(request=payload, route=d["route"], merge=d["merge"], queries=body["retrieval_queries"],
                candidates=len(d["candidates"]), returned=body["citations"], context=g["context_ids"],
                context_bytes=g["context_bytes"], cited=g["cited_ids"], outside=g["outside_context"],
                usage=d["usage"], planners=[b["planner"] for b in d["branches"] if "planner" in b],
                answer={key: g[key] for key in ("model", "input_tokens", "output_tokens")},
                ms={key: round(value, 2) for key, value in d["ms"].items()})


if __name__ == "__main__":
    report = {}
    for strategy in ("dense", "hybrid", "rerank", "graph", "adaptive"):
        question = "什么是 RAG？" if strategy != "adaptive" else "什么是 RAG？如何进行向量检索？"
        rewrite = "step-back" if strategy == "hybrid" else "original"
        result = check(strategy, question, rewrite)
        report[strategy] = result
        print(strategy, result["route"], result["context_bytes"], result["outside"], flush=True)
    Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
