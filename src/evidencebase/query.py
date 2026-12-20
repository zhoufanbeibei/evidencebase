from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Literal

from evidencebase.context import compact_context, extract_citation_ids
from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.generation import QwenChatProvider
from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query_rewriting import QwenQueryRewriter
from evidencebase.query_rewriting import RewriteStrategy
from evidencebase.retrieval.adaptive import plan
from evidencebase.retrieval.fusion import fuse_queries, rrf_fuse, search_branches
from evidencebase.retrieval.hybrid import HybridRetriever
from evidencebase.retrieval.reranker import QwenReranker


RetrievalStrategy = Literal["dense", "hybrid", "rerank", "graph", "adaptive"]


def build_context(hits: list[dict]) -> str:
    blocks = []
    for hit in hits:
        entity = hit["entity"]
        blocks.append(
            "\n".join(
                [
                    f"chunk_id: {entity['chunk_id']}",
                    f"title: {entity['title']}",
                    f"source_url: {entity['source_url']}",
                    f"text: {entity['text']}",
                ]
            )
        )
    return "\n\n---\n\n".join(blocks)


def answer_question(
    question: str,
    uri: Path | None,
    collection_name: str,
    limit: int = 5,
    strategy: RetrievalStrategy = "dense",
    chunks_path: Path | None = None,
    graph_db: Path | None = None,
    rrf_k: int = 60,
    candidate_limit: int = 10,
    rewrite_strategy: RewriteStrategy = "original",
) -> tuple[str, list[dict]]:
    answer, hits, _ = answer_question_with_trace(
        question=question,
        uri=uri,
        collection_name=collection_name,
        limit=limit,
        strategy=strategy,
        chunks_path=chunks_path,
        graph_db=graph_db,
        rrf_k=rrf_k,
        candidate_limit=candidate_limit,
        rewrite_strategy=rewrite_strategy,
    )
    return answer, hits


def answer_question_with_trace(
    question: str,
    uri: Path | None,
    collection_name: str,
    limit: int = 5,
    strategy: RetrievalStrategy = "dense",
    chunks_path: Path | None = None,
    graph_db: Path | None = None,
    rrf_k: int = 60,
    candidate_limit: int = 10,
    rewrite_strategy: RewriteStrategy = "original",
    document_id: str | None = None,
    context_bytes: int | None = None,
    trace: dict | None = None,
) -> tuple[str, list[dict], list[str]]:
    started = perf_counter()
    if context_bytes is not None and context_bytes <= 0:
        raise ValueError("context_bytes must be positive")
    adaptive = strategy == "adaptive"
    if adaptive:
        if rewrite_strategy not in {"original", "decompose"}:
            raise ValueError("adaptive handles decomposition; choose original or decompose")
        strategy, queries = plan(question, document_id)
        rewrite_strategy = "decompose"
        if strategy == "rerank" and candidate_limit < limit:
            raise ValueError("candidate_limit must be at least limit")
    if document_id and strategy != "hybrid":
        raise ValueError("document_id requires hybrid retrieval")
    if strategy not in {"dense", "hybrid", "rerank", "graph"}:
        raise ValueError(f"unsupported retrieval strategy: {strategy}")
    if rewrite_strategy not in {"original", "multi-query", "step-back", "auto", "decompose"}:
        raise ValueError(f"unsupported rewrite strategy: {rewrite_strategy}")
    if strategy in {"hybrid", "rerank"} and chunks_path is None:
        raise ValueError(
            f"chunks_path is required for the {strategy} retrieval strategy"
        )
    if strategy == "graph" and graph_db is None:
        raise ValueError("graph_db is required for the graph retrieval strategy")
    if strategy == "graph" and chunks_path is None:
        raise ValueError("chunks_path is required for the graph retrieval strategy")
    if strategy == "graph" and uri is None:
        raise ValueError("uri is required for the graph retrieval strategy")
    if strategy != "graph" and uri is None:
        raise ValueError(f"uri is required for the {strategy} retrieval strategy")

    if not adaptive:
        queries = ([question] if rewrite_strategy == "original"
                   else QwenQueryRewriter.from_env().rewrite(question, rewrite_strategy))

    if strategy == "graph":
        embedding_provider = QwenEmbeddingProvider.from_env()
        index = MilvusVectorIndex(uri, collection_name, embedding_provider.dimensions)
        retriever = HybridRetriever(
            embedding_provider=embedding_provider,
            vector_index=index,
            keyword_index=BM25KeywordIndex(load_chunks(chunks_path)),
        )
        graph_index = SQLiteGraphIndex(graph_db)
        planner = QwenGraphQueryPlanner.from_env()
        fused_results = []
        for query in queries:
            hybrid_results = retriever.search(
                query,
                limit=candidate_limit,
                rrf_k=rrf_k,
            )
            graph_results = graph_index.search(
                query,
                planner=planner,
                limit=candidate_limit,
            )
            fused_results.append(
                rrf_fuse(
                    [hybrid_results, graph_results],
                    limit=candidate_limit,
                    rrf_k=rrf_k,
                )
            )
        hits = fuse_queries(fused_results, limit, rrf_k, rewrite_strategy)
        graph_index.close()
    else:
        embedding_provider = QwenEmbeddingProvider.from_env()
        index = MilvusVectorIndex(uri, collection_name, embedding_provider.dimensions)

        split = rewrite_strategy == "decompose" and len(queries) > 1
        if split:
            vectors = embedding_provider.embed_documents(queries)
        if strategy == "dense":
            if not split:
                vectors = [embedding_provider.embed_query(q) for q in queries]
            dense_results = search_branches(
                lambda vector: index.search(vector, limit=limit), vectors, rewrite_strategy,
            )
            hits = fuse_queries(dense_results, limit, rrf_k, rewrite_strategy)
        else:
            retriever = HybridRetriever(
                embedding_provider=embedding_provider,
                vector_index=index,
                keyword_index=BM25KeywordIndex(load_chunks(chunks_path)),
            )
            if document_id:
                retriever.restrict_document(document_id)
            candidate_limit_for_query = limit if strategy == "hybrid" else candidate_limit
            if split:
                query_results = search_branches(
                    lambda pair: retriever.search_vector(*pair, candidate_limit_for_query, rrf_k),
                    list(zip(queries, vectors, strict=True)), rewrite_strategy,
                )
            else:
                query_results = [
                    retriever.search(q, limit=candidate_limit_for_query, rrf_k=rrf_k)
                    for q in queries
                ]
            hits = fuse_queries(query_results, candidate_limit_for_query, rrf_k, rewrite_strategy)
            if strategy == "rerank":
                hits = QwenReranker.from_env().rerank(
                    question, hits, top_n=candidate_limit if adaptive else limit,
                )[:limit]
    if adaptive:
        for hit in hits:
            hit["route"] = strategy
    answer = generate_answer(question, hits, context_bytes, trace)
    if trace is not None:
        trace["total_ms"] = (perf_counter() - started) * 1000
    return answer, hits, queries


def generate_answer(question, hits, context_bytes=None, trace=None):
    started = perf_counter()
    if context_bytes is None:
        context = build_context(hits)
        ids = [hit["entity"]["chunk_id"] for hit in hits]
    else:
        context, ids = compact_context(hits, context_bytes)
    chat = QwenChatProvider.from_env()
    answer = chat.answer(question, context)
    if trace is not None:
        cited = extract_citation_ids(answer)
        trace.update(
            chat.last_usage, context_ids=ids, context_bytes=len(context.encode()),
            cited_ids=cited, outside_context=sorted(set(cited) - set(ids)),
            generation_ms=(perf_counter() - started) * 1000,
        )
    return answer
