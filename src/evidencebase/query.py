from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Literal

from evidencebase.context import compact_context, extract_citation_ids
from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.expansion import balanced_context, expand
from evidencebase.generation import QwenChatProvider
from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query_rewriting import QwenQueryRewriter
from evidencebase.query_rewriting import RewriteStrategy
from evidencebase.retrieval.trace import ranked, summarize, timed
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
    details: dict | None = None,
    expansion: str = "none",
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

    usage = {}
    if not adaptive:
        queries = [question]
        if rewrite_strategy != "original":
            rewriter = QwenQueryRewriter.from_env()
            queries = rewriter.rewrite(question, rewrite_strategy)
            if details is not None and rewrite_strategy in ("step-back", "multi-query"):
                usage["rewrite"] = rewriter.chat_provider.last_usage

    branches = [None] * len(queries)
    if details is not None:
        branches = [{"query": q} for q in queries]
        merge = "single" if len(queries) == 1 else (
            "round_robin" if rewrite_strategy == "decompose" else "rrf")
        details.update(route=strategy, adaptive=adaptive, rewrite=rewrite_strategy, merge=merge,
                       rrf_k=rrf_k, document_id=document_id, branches=branches, usage=usage,
                       budget=context_bytes, ms={"plan": (perf_counter() - started) * 1000})

    setup = perf_counter()
    embedding_provider = QwenEmbeddingProvider.from_env()
    index = MilvusVectorIndex(uri, collection_name, embedding_provider.dimensions)
    if expansion != "none" and (chunks_path is None or context_bytes is None):
        raise ValueError("扩展需要文本块文件和上下文预算")
    corpus = load_chunks(chunks_path) if strategy != "dense" or expansion != "none" else None
    if strategy != "dense":
        retriever = HybridRetriever(
            embedding_provider=embedding_provider,
            vector_index=index,
            keyword_index=BM25KeywordIndex(corpus),
        )
        if document_id:
            retriever.restrict_document(document_id)
    if strategy == "graph":
        graph_index = SQLiteGraphIndex(graph_db)
        planner = QwenGraphQueryPlanner.from_env()
    if details is not None:
        details["ms"]["setup"] = (perf_counter() - setup) * 1000

    retrieval = perf_counter()
    split = rewrite_strategy == "decompose" and len(queries) > 1
    pool_size = candidate_limit if strategy == "rerank" else limit
    if strategy == "graph":
        results = []
        try:
            for query, branch in zip(queries, branches, strict=True):
                hybrid = retriever.search(query, limit=candidate_limit, rrf_k=rrf_k,
                                          **({"branch": branch} if branch else {}))
                graph = ranked(branch, "graph", graph_index.search, query,
                               planner=planner, limit=candidate_limit)
                if branch is not None:
                    branch["planner"] = planner.chat_provider.last_usage
                results.append(ranked(branch, "graph_rrf", rrf_fuse,
                                      [hybrid, graph], candidate_limit, rrf_k))
        finally:
            graph_index.close()
    else:
        if split:
            vectors = timed(details, "batch_embed", embedding_provider.embed_documents, queries)
        if strategy == "dense":
            if not split:
                vectors = [timed(b, "embed", embedding_provider.embed_query, q)
                           for q, b in zip(queries, branches, strict=True)]
            results = search_branches(
                lambda pair: ranked(pair[1], "dense", index.search, pair[0], limit=limit),
                list(zip(vectors, branches, strict=True)), rewrite_strategy,
            )
        elif split:
            results = search_branches(
                lambda item: retriever.search_vector(item[0], item[1], pool_size, rrf_k, item[2]),
                list(zip(queries, vectors, branches, strict=True)), rewrite_strategy,
            )
        else:
            results = [
                retriever.search(q, limit=pool_size, rrf_k=rrf_k, **({"branch": b} if b else {}))
                for q, b in zip(queries, branches, strict=True)
            ]
    if details is not None:
        details["ms"]["retrieval"] = (perf_counter() - retrieval) * 1000
        usage["embed"] = {"model": embedding_provider.model, "tokens": embedding_provider.total_tokens}
    hits = ranked(details, "candidates", fuse_queries, results, pool_size, rrf_k, rewrite_strategy)
    if strategy == "rerank":
        reranker = QwenReranker.from_env()
        hits = ranked(details, "reranked", reranker.rerank, question, hits,
                      top_n=candidate_limit if adaptive else limit)[:limit]
        if details is not None:
            usage["rerank"] = {"model": reranker.model, "tokens": reranker.last_tokens}
    if adaptive:
        for hit in hits:
            hit["route"] = strategy
    if details is not None:
        summarize(details)
    if expansion == "none":
        answer = generate_answer(question, hits, context_bytes, trace, details)
    else:
        expanded = expand(hits, corpus, expansion)
        answer = generate_answer(question, expanded, context_bytes, trace, details, anchors=len(hits))
        extra = expanded[len(hits):]
        if trace is not None:
            trace["expansion"] = expansion
            trace["expanded_from"] = {h["entity"]["chunk_id"]: h["expanded_from"] for h in extra}
        if details is not None:
            details["expanded"] = extra
    if trace is not None:
        trace["total_ms"] = (perf_counter() - started) * 1000
    return answer, hits, queries


def generate_answer(question, hits, context_bytes=None, trace=None, details=None, *, anchors=None):
    started = perf_counter()
    if anchors is not None:
        context, ids = balanced_context(question, hits, context_bytes, anchors)
    elif context_bytes is None:
        context = build_context(hits)
        ids = [hit["entity"]["chunk_id"] for hit in hits]
    else:
        context, ids = compact_context(hits, context_bytes)
    if details is not None:
        details["context"] = context
        details["ms"]["context"] = (perf_counter() - started) * 1000
    chat = QwenChatProvider.from_env()
    answer = timed(details, "answer", chat.answer, question, context)
    if trace is not None:
        cited = extract_citation_ids(answer)
        trace.update(
            chat.last_usage, context_ids=ids, context_bytes=len(context.encode()),
            cited_ids=cited, outside_context=sorted(set(cited) - set(ids)),
            generation_ms=(perf_counter() - started) * 1000,
        )
    return answer
