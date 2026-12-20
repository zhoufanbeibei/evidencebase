from __future__ import annotations

import json
import time
import hashlib
from math import ceil
from statistics import median

from evidencebase.evaluation.ranking import canonical_sources, source_scores, summarize
from pathlib import Path

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query_rewriting import QwenQueryRewriter
from evidencebase.query_rewriting import RewriteStrategy
from evidencebase.retrieval.fusion import rrf_fuse
from evidencebase.retrieval.reranker import QwenReranker


def load_questions(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def validate_labels(questions, chunks):
    evidence = {item["chunk_id"]: item for item in chunks}
    documents = {item["document_id"] for item in chunks}
    mappings = {}
    for item in questions:
        key = item["id"]
        ids = item["expected_source_ids"]
        if key in mappings or not set(ids) <= documents:
            raise ValueError(f"{key}: duplicate id or unknown source")
        aliases = mappings[key] = {}
        for doc, alternatives in item.get("alternatives", {}).items():
            if doc not in ids:
                raise ValueError(f"{key}: unknown source group")
            point = item["answer_points"][ids.index(doc)]
            for chunk in alternatives:
                row = evidence.get(chunk)
                if not row or point not in row["text"] or row["document_id"] in ids + list(aliases):
                    raise ValueError(f"{key}: invalid alternative {chunk}")
                aliases[row["document_id"]] = doc
        if "facts" in item and (not item["facts"] or any(
            not isinstance(group, list) or not group or not all(isinstance(t, str) and t.strip() for t in group)
            for group in item["facts"]
        )):
            raise ValueError(f"{key}: invalid facts")
        if (item["question_type"] == "unanswerable") != (not ids):
            raise ValueError(f"{key}: missing or contradictory sources")
        if "evidence_chunk_ids" in item:
            for doc, chunk, point in zip(ids, item["evidence_chunk_ids"], item["answer_points"], strict=True):
                row = evidence.get(chunk)
                if not row or row["document_id"] != doc or not point or point not in row["text"]:
                    raise ValueError(f"{key}: invalid evidence {chunk}")
    return mappings


def _hit_expected_source(results: list[dict], expected_sources: set[str]) -> bool:
    return any(
        result["entity"]["document_id"] in expected_sources
        for result in results
    )


def evaluate_retrieval(
    questions_path: Path,
    chunks_path: Path,
    uri: Path,
    collection_name: str,
    top_k: int = 5,
    rrf_k: int = 60,
    with_rerank: bool = False,
    candidate_limit: int = 10,
    rewrite_strategy: RewriteStrategy = "original",
) -> dict:
    if rewrite_strategy not in {"original", "multi-query", "step-back", "auto"}:
        raise ValueError(f"unsupported rewrite strategy: {rewrite_strategy}")

    questions = load_questions(questions_path)
    chunks = load_chunks(chunks_path)
    if not questions or top_k < 1:
        raise ValueError("Provide questions and positive top_k")
    mappings = validate_labels(questions, chunks)
    total = len(questions)
    questions = [item for item in questions if item["expected_source_ids"]]
    if not questions:
        raise ValueError("Retrieval requires at least one answerable question")
    provider = QwenEmbeddingProvider.from_env()
    vector_index = MilvusVectorIndex(uri, collection_name, provider.dimensions)
    keyword_index = BM25KeywordIndex(chunks)
    rewriter = (
        QwenQueryRewriter.from_env()
        if rewrite_strategy != "original"
        else None
    )

    query_sets = []
    rewrite_latency = []
    for item in questions:
        rewrite_started = time.perf_counter()
        queries = (
            [item["question"]]
            if rewriter is None
            else rewriter.rewrite(item["question"], rewrite_strategy)
        )
        query_sets.append(queries)
        rewrite_latency.append((time.perf_counter() - rewrite_started) * 1000)

    flat_queries = [query for queries in query_sets for query in queries]
    embedding_started = time.perf_counter()
    flat_embeddings = provider.embed_documents(flat_queries)
    embedding_ms = (time.perf_counter() - embedding_started) * 1000
    reranker = QwenReranker.from_env() if with_rerank else None

    cases = []
    dense_hits = 0
    hybrid_hits = 0
    rerank_hits = 0
    dense_latency = []
    hybrid_latency = []
    rerank_latency = []
    embedding_offset = 0

    for question, queries in zip(questions, query_sets, strict=True):
        query_embeddings = flat_embeddings[
            embedding_offset : embedding_offset + len(queries)
        ]
        embedding_offset += len(queries)
        expected = set(question["expected_source_ids"])

        dense_started = time.perf_counter()
        dense_results_by_query = [
            vector_index.search(query_embedding, limit=top_k)
            for query_embedding in query_embeddings
        ]
        dense_results = _fuse_query_results(
            dense_results_by_query,
            limit=top_k,
            rrf_k=rrf_k,
        )
        dense_latency.append((time.perf_counter() - dense_started) * 1000)

        hybrid_started = time.perf_counter()
        hybrid_results_by_query = [
            rrf_fuse(
                [
                    dense_results_for_query,
                    keyword_index.search(query, limit=top_k),
                ],
                limit=top_k,
                rrf_k=rrf_k,
            )
            for query, dense_results_for_query in zip(
                queries,
                dense_results_by_query,
                strict=True,
            )
        ]
        hybrid_results = _fuse_query_results(
            hybrid_results_by_query,
            limit=top_k,
            rrf_k=rrf_k,
        )
        hybrid_latency.append((time.perf_counter() - hybrid_started) * 1000)

        aliases = mappings[question["id"]]
        accepted = expected.union(aliases)
        dense_hit = _hit_expected_source(dense_results, accepted)
        hybrid_hit = _hit_expected_source(hybrid_results, accepted)
        dense_hits += int(dense_hit)
        hybrid_hits += int(hybrid_hit)
        case = {
            "id": question["id"],
            "question_type": question["question_type"],
            "dense_hit": dense_hit,
            "hybrid_hit": hybrid_hit,
            "expected_source_ids": sorted(expected),
            "rewrite_queries": queries,
            "dense_chunks": [item["entity"]["chunk_id"] for item in dense_results],
            "hybrid_chunks": [item["entity"]["chunk_id"] for item in hybrid_results],
        }

        if aliases:
            case["source_aliases"] = aliases
        if reranker is not None:
            rerank_started = time.perf_counter()
            candidates_by_query = [
                rrf_fuse(
                    [
                        vector_index.search(
                            query_embedding,
                            limit=candidate_limit,
                        ),
                        keyword_index.search(query, limit=candidate_limit),
                    ],
                    limit=candidate_limit,
                    rrf_k=rrf_k,
                )
                for query, query_embedding in zip(
                    queries,
                    query_embeddings,
                    strict=True,
                )
            ]
            candidates = _fuse_query_results(
                candidates_by_query,
                limit=candidate_limit,
                rrf_k=rrf_k,
            )
            rerank_results = reranker.rerank(
                question["question"],
                candidates,
                top_n=top_k,
            )
            rerank_latency.append((time.perf_counter() - rerank_started) * 1000)
            case["candidate_chunks"] = [item["entity"]["chunk_id"] for item in candidates]
            case["rerank_tokens"] = reranker.last_tokens
            rerank_hit = _hit_expected_source(rerank_results, accepted)
            rerank_hits += int(rerank_hit)
            case["rerank_hit"] = rerank_hit
            case["rerank_chunks"] = [
                item["entity"]["chunk_id"] for item in rerank_results
            ]
        cases.append(case)

    count = len(questions)
    report = {
        "question_count": count,
        "excluded_unanswerable": total - count,
        "top_k": top_k,
        "rrf_k": rrf_k,
        "dense": {
            "hit_count": dense_hits,
            "recall_at_k": dense_hits / count,
        },
        "hybrid": {
            "hit_count": hybrid_hits,
            "recall_at_k": hybrid_hits / count,
        },
        "rewrite": {
            "strategy": rewrite_strategy,
            "query_count_total": sum(len(queries) for queries in query_sets),
            "query_count_mean": sum(len(queries) for queries in query_sets) / count,
        },
        "usage": {"embedding_tokens": provider.total_tokens},
        "latency_ms": {
            "embedding_batch_total": embedding_ms,
            "dense_mean": sum(dense_latency) / count,
            "hybrid_mean": sum(hybrid_latency) / count,
            "dense_p95": _p95(dense_latency),
            "hybrid_p95": _p95(hybrid_latency),
            "rewrite_mean": sum(rewrite_latency) / count,
            "rewrite_p95": _p95(rewrite_latency),
        },
        "cases": cases,
    }
    if reranker is not None:
        tokens = [case["rerank_tokens"] for case in cases]
        report["usage"]["rerank_tokens"] = sum(tokens) if None not in tokens else None
        report["rerank"] = {
            "model": reranker.model,
            "hit_count": rerank_hits,
            "recall_at_k": rerank_hits / count,
            "candidate_limit": candidate_limit,
        }
        report["latency_ms"]["rerank_mean"] = sum(rerank_latency) / count
        report["latency_ms"]["rerank_p95"] = _p95(rerank_latency)
    sources = {chunk["chunk_id"]: chunk["document_id"] for chunk in chunks}
    report["config"] = {
        "embedding": provider.model,
        "questions_sha256": hashlib.sha256(questions_path.read_bytes()).hexdigest(),
        "chunks_sha256": hashlib.sha256(chunks_path.read_bytes()).hexdigest(),
    }
    for name, times in (("dense", dense_latency), ("hybrid", hybrid_latency), ("rerank", rerank_latency)):
        if not times:
            continue
        report["latency_ms"][name + "_p50"] = median(times)
        rows = []
        for case in cases:
            ids = [sources[key] for key in case[name + "_chunks"]]
            ids = canonical_sources(ids, case.get("source_aliases", {}))
            score = source_scores(ids, set(case["expected_source_ids"]), top_k)
            case[name + "_scores"] = score
            rows.append(score)
        report[name]["source_metrics"] = summarize(rows)
        report[name]["by_type"] = {
            kind: summarize([case[name + "_scores"] for case in cases if case["question_type"] == kind])
            for kind in sorted({case["question_type"] for case in cases})
        }
    return report


def _fuse_query_results(
    result_lists: list[list[dict]],
    limit: int,
    rrf_k: int,
) -> list[dict]:
    if len(result_lists) == 1:
        return result_lists[0][:limit]
    return rrf_fuse(result_lists, limit=limit, rrf_k=rrf_k)


def _p95(values: list[float]) -> float:
    return sorted(values)[max(0, ceil(len(values) * 0.95) - 1)]
