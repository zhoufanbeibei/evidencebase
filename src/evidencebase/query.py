from __future__ import annotations

from pathlib import Path
from typing import Literal

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.generation import QwenChatProvider
from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query_rewriting import QwenQueryRewriter
from evidencebase.query_rewriting import RewriteStrategy
from evidencebase.retrieval.fusion import rrf_fuse
from evidencebase.retrieval.hybrid import HybridRetriever
from evidencebase.retrieval.reranker import QwenReranker


RetrievalStrategy = Literal["dense", "hybrid", "rerank", "graph"]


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
) -> tuple[str, list[dict], list[str]]:
    if document_id and strategy != "hybrid":
        raise ValueError("document_id requires hybrid retrieval")
    if strategy not in {"dense", "hybrid", "rerank", "graph"}:
        raise ValueError(f"unsupported retrieval strategy: {strategy}")
    if rewrite_strategy not in {"original", "multi-query", "step-back", "auto"}:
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

    if rewrite_strategy == "original":
        queries = [question]
    else:
        queries = QwenQueryRewriter.from_env().rewrite(question, rewrite_strategy)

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
        hits = _fuse_query_results(fused_results, limit=limit, rrf_k=rrf_k)
        graph_index.close()
    else:
        embedding_provider = QwenEmbeddingProvider.from_env()
        index = MilvusVectorIndex(uri, collection_name, embedding_provider.dimensions)

        if strategy == "dense":
            dense_results = [
                index.search(embedding_provider.embed_query(query), limit=limit)
                for query in queries
            ]
            hits = _fuse_query_results(dense_results, limit=limit, rrf_k=rrf_k)
        else:
            retriever = HybridRetriever(
                embedding_provider=embedding_provider,
                vector_index=index,
                keyword_index=BM25KeywordIndex(load_chunks(chunks_path)),
            )
            if document_id:
                retriever.restrict_document(document_id)
            candidate_limit_for_query = limit if strategy == "hybrid" else candidate_limit
            query_results = [
                retriever.search(
                    query,
                    limit=candidate_limit_for_query,
                    rrf_k=rrf_k,
                )
                for query in queries
            ]
            if strategy == "hybrid":
                hits = _fuse_query_results(query_results, limit=limit, rrf_k=rrf_k)
            else:
                candidates = _fuse_query_results(
                    query_results,
                    limit=candidate_limit,
                    rrf_k=rrf_k,
                )
                hits = QwenReranker.from_env().rerank(
                    question,
                    candidates,
                    top_n=limit,
                )

    answer = QwenChatProvider.from_env().answer(question, build_context(hits))
    return answer, hits, queries


def _fuse_query_results(
    result_lists: list[list[dict]],
    limit: int,
    rrf_k: int,
) -> list[dict]:
    if len(result_lists) == 1:
        return result_lists[0][:limit]
    return rrf_fuse(result_lists, limit=limit, rrf_k=rrf_k)
