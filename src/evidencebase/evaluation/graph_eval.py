from __future__ import annotations

import json
import time
from pathlib import Path

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.retrieval.fusion import rrf_fuse
from evidencebase.retrieval.hybrid import HybridRetriever


def evaluate_graph(
    questions_path: Path,
    graph_db: Path,
    top_k: int = 5,
    chunks_path: Path | None = None,
    uri: Path | None = None,
) -> dict:
    questions = _load_questions(questions_path)
    planner = QwenGraphQueryPlanner.from_env()
    index = SQLiteGraphIndex(graph_db)
    hybrid_retriever = None
    if chunks_path is not None or uri is not None:
        if chunks_path is None or uri is None:
            raise ValueError("chunks_path and uri must be provided together")
        provider = QwenEmbeddingProvider.from_env()
        hybrid_retriever = HybridRetriever(
            embedding_provider=provider,
            vector_index=MilvusVectorIndex(
                uri, "evidencebase_chunks", provider.dimensions
            ),
            keyword_index=BM25KeywordIndex(load_chunks(chunks_path)),
        )

    cases = []
    graph_latencies = []
    augmented_latencies = []
    hits = 0
    augmented_hits = 0
    try:
        for question in questions:
            started = time.perf_counter()
            graph_results = index.search(
                question["question"],
                planner=planner,
                limit=top_k,
            )
            graph_latencies.append((time.perf_counter() - started) * 1000)
            expected = set(question["expected_source_ids"])
            graph_sources = {
                item["entity"]["document_id"] for item in graph_results
            }
            graph_hit = bool(graph_sources & expected)
            hits += int(graph_hit)
            case = {
                "id": question["id"],
                "question_type": question["question_type"],
                "graph_hit": graph_hit,
                "expected_source_ids": sorted(expected),
                "graph_chunks": [
                    item["entity"]["chunk_id"] for item in graph_results
                ],
                "graph_entities": sorted(
                    {
                        entity
                        for item in graph_results
                        for entity in item.get("graph_entities", [])
                    }
                ),
            }
            if hybrid_retriever is not None:
                augmented_started = time.perf_counter()
                hybrid_results = hybrid_retriever.search(
                    question["question"],
                    limit=top_k,
                    rrf_k=60,
                )
                augmented_results = rrf_fuse(
                    [hybrid_results, graph_results],
                    limit=top_k,
                    rrf_k=60,
                )
                augmented_sources = {
                    item["entity"]["document_id"]
                    for item in augmented_results
                }
                augmented_hit = bool(augmented_sources & expected)
                augmented_hits += int(augmented_hit)
                case["graph_augmented_hit"] = augmented_hit
                case["graph_augmented_chunks"] = [
                    item["entity"]["chunk_id"] for item in augmented_results
                ]
                augmented_latencies.append(
                    (time.perf_counter() - augmented_started) * 1000
                )
            cases.append(case)
    finally:
        index.close()

    count = len(questions)
    report = {
        "question_count": count,
        "top_k": top_k,
        "graph": {
            "hit_count": hits,
            "recall_at_k": hits / count if count else 0.0,
        },
        "latency_ms": {
            "graph_mean": sum(graph_latencies) / count if count else 0.0,
            "graph_p95": _p95(graph_latencies),
        },
        "cases": cases,
    }
    if hybrid_retriever is not None:
        report["graph_augmented"] = {
            "hit_count": augmented_hits,
            "recall_at_k": augmented_hits / count if count else 0.0,
        }
        report["latency_ms"]["graph_augmented_mean"] = (
            sum(augmented_latencies) / count if count else 0.0
        )
        report["latency_ms"]["graph_augmented_p95"] = _p95(augmented_latencies)
    return report


def evaluate_graph_backends(
    questions_path: Path,
    sqlite_graph_db: Path,
    neo4j_index,
    top_k: int = 5,
    secondary_name: str = "neo4j",
) -> dict:
    """Compare SQLite and Neo4j graph retrieval on the same labeled questions."""
    questions = _load_questions(questions_path)
    planner = QwenGraphQueryPlanner.from_env()
    sqlite_index = SQLiteGraphIndex(sqlite_graph_db)
    backends = {
        "sqlite": sqlite_index,
        secondary_name: neo4j_index,
    }
    reports = {}
    try:
        for name, index in backends.items():
            hits = 0
            latencies = []
            cases = []
            for question in questions:
                started = time.perf_counter()
                results = index.search(
                    question["question"], planner=planner, limit=top_k
                )
                latencies.append((time.perf_counter() - started) * 1000)
                expected = set(question["expected_source_ids"])
                sources = {
                    item["entity"]["document_id"] for item in results
                }
                hit = bool(sources & expected)
                hits += int(hit)
                cases.append(
                    {
                        "id": question["id"],
                        "hit": hit,
                        "chunks": [item["entity"]["chunk_id"] for item in results],
                    }
                )
            count = len(questions)
            reports[name] = {
                "hit_count": hits,
                "recall_at_k": hits / count if count else 0.0,
                "latency_mean_ms": sum(latencies) / count if count else 0.0,
                "latency_p95_ms": _p95(latencies),
                "cases": cases,
            }
    finally:
        sqlite_index.close()
        neo4j_index.close()

    sqlite_cases = {case["id"]: case for case in reports["sqlite"]["cases"]}
    secondary_cases = {
        case["id"]: case for case in reports[secondary_name]["cases"]
    }
    agreement = {
        "case_count": len(questions),
        "same_hit_count": sum(
            sqlite_cases[item_id]["hit"] == secondary_cases[item_id]["hit"]
            for item_id in sqlite_cases.keys() & secondary_cases.keys()
        ),
    }
    return {
        "question_count": len(questions),
        "top_k": top_k,
        "backends": reports,
        "agreement": agreement,
    }


def _load_questions(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    return sorted(values)[max(0, int(len(values) * 0.95) - 1)]
