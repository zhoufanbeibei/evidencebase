"""Replay a question set against the saved decompose baseline."""
import hashlib
import json
import sys
from pathlib import Path
from statistics import mean
from time import perf_counter

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.evaluation.ranking import canonical_sources, cover, source_scores, summarize
from evidencebase.evaluation.retrieval_eval import load_questions, validate_labels
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.retrieval.adaptive import plan
from evidencebase.retrieval.fusion import fuse_queries, search_branches
from evidencebase.retrieval.hybrid import HybridRetriever
from evidencebase.retrieval.reranker import QwenReranker


def rank_branches(question, pairs, retriever, reranker, candidate_limit, rrf_k):
    branches = search_branches(
        lambda pair: retriever.search_vector(*pair, candidate_limit, rrf_k), pairs, "decompose"
    )
    candidates = fuse_queries(branches, candidate_limit, rrf_k, "decompose")
    ranked = reranker.rerank(question, candidates, top_n=candidate_limit)
    return ranked, branches


def evaluate(uri, questions=Path("data/eval/engineering_dev_v2.jsonl"),
             baseline=Path("experiments/ranking/phase31_decompose.json")):
    base = json.loads(baseline.read_text("utf8"))
    if base["rewrite"]["strategy"] != "decompose":
        raise ValueError("Expected a decompose baseline")
    chunks = Path("data/chunks/engineering.jsonl")
    for name, path in [("questions", questions), ("chunks", chunks)]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != base["config"][name + "_sha256"]:
            raise ValueError(f"Snapshot mismatch: {path}")
    rows = load_questions(questions)
    corpus = load_chunks(chunks)
    aliases = validate_labels(rows, corpus)
    provider = QwenEmbeddingProvider.from_env()
    reranker = QwenReranker.from_env()
    if provider.model != base["config"]["embedding"] or reranker.model != base["rerank"]["model"]:
        raise ValueError("Model mismatch")
    index = MilvusVectorIndex(uri, "evidencebase_chunks", provider.dimensions)
    retriever = HybridRetriever(provider, index, BM25KeywordIndex(corpus))
    k, pool = base["top_k"], base["rerank"]["candidate_limit"]
    cases = []
    positives = [q for q in rows if q["expected_source_ids"]]
    for q, old in zip(positives, base["cases"], strict=True):
        if old["id"] != q["id"]:
            raise ValueError("Question order mismatch")
        started = perf_counter()
        route, queries = plan(q["question"])
        vectors = provider.embed_documents(queries)
        if route == "dense":
            ranked = selected = index.search(vectors[0], limit=k)
        else:
            ranked, branches = rank_branches(
                q["question"], list(zip(queries, vectors, strict=True)), retriever,
                reranker, pool, base["rrf_k"],
            )
            selected = cover(ranked, branches, k)
        case = dict(id=q["id"], route=route, queries=queries,
                    latency_ms=(perf_counter() - started) * 1000,
                    rerank_tokens=reranker.last_tokens if route == "rerank" else 0,
                    baseline=old["rerank_scores"])
        for name, hits in [("adaptive", ranked[:k]), ("protected", selected)]:
            docs = canonical_sources((h["entity"]["document_id"] for h in hits), aliases[q["id"]])
            case[name] = source_scores(docs, set(q["expected_source_ids"]), k)
            case[name + "_chunks"] = [h["entity"]["chunk_id"] for h in hits]
        cases.append(case)
    tokens = [c["rerank_tokens"] for c in cases]
    return dict(config=base["config"], reranker=reranker.model, top_k=k, candidate_limit=pool,
                rrf_k=base["rrf_k"], rerank_calls=sum(c["route"] == "rerank" for c in cases),
                embedding_tokens=provider.total_tokens, rerank_tokens=sum(tokens) if None not in tokens else None,
                mean_ms=mean(c["latency_ms"] for c in cases),
                scores={n: summarize([c[n] for c in cases]) for n in ("baseline", "adaptive", "protected")},
                cases=cases)


if __name__ == "__main__":
    uri, output = map(Path, sys.argv[1:])
    if not uri.exists():
        raise FileNotFoundError(uri)
    result = evaluate(uri)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
