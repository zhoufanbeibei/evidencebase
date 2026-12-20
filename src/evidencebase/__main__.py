from __future__ import annotations

import argparse
import json
from pathlib import Path

from evidencebase.ingestion.pipeline import ingest_manifest
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.pipeline import build_vector_index
from evidencebase.evaluation.answer_eval import evaluate_answers
from evidencebase.evaluation.answer_eval import evaluate_backend_answers
from evidencebase.evaluation.answer_eval import summarize_answer_reports
from evidencebase.evaluation.graph_eval import evaluate_graph
from evidencebase.evaluation.graph_eval import evaluate_graph_backends
from evidencebase.evaluation.graph_eval import summarize_backend_reports
from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.graph import build_graph
from evidencebase.graph import export_neo4j_cypher
from evidencebase.graph import Neo4jGraphIndex
from evidencebase.graph import import_neo4j_cypher
from evidencebase.lightrag import LightRAGHttpIndex
from evidencebase.generation import QwenChatProvider
from evidencebase.incremental import sync_index
from evidencebase.query import answer_question_with_trace
from evidencebase.retrieval.hybrid import HybridRetriever
from evidencebase.evaluation.retrieval_eval import evaluate_retrieval


def main() -> None:
    parser = argparse.ArgumentParser(description="EvidenceBase local commands")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser("ingest", help="Build chunk JSONL from a manifest")
    ingest_parser.add_argument("--manifest", type=Path, required=True)
    ingest_parser.add_argument("--output", type=Path, required=True)
    ingest_parser.add_argument("--chunk-size", type=int, default=800)
    ingest_parser.add_argument("--chunk-overlap", type=int, default=120)

    index_parser = subparsers.add_parser("index", help="Build a Milvus Lite vector index")
    index_parser.add_argument("--chunks", type=Path, required=True)
    index_parser.add_argument("--uri", type=Path, required=True)
    index_parser.add_argument("--collection", default="evidencebase_chunks")
    index_parser.add_argument("--recreate", action="store_true")

    sync_parser = subparsers.add_parser(
        "sync",
        help="Synchronize added, changed, and removed manifest documents",
    )
    sync_parser.add_argument("--manifest", type=Path, required=True)
    sync_parser.add_argument("--chunks", type=Path, required=True)
    sync_parser.add_argument("--dry-run", action="store_true", help="Preview document changes without writes or API calls")
    sync_parser.add_argument("--graph-db", type=Path, help="Maintain a dedicated SQLite graph for this manifest")
    sync_parser.add_argument("--state", type=Path, required=True)
    sync_parser.add_argument("--uri", type=Path, required=True)
    sync_parser.add_argument("--collection", default="evidencebase_chunks")
    sync_parser.add_argument("--chunk-size", type=int, default=800)
    sync_parser.add_argument("--chunk-overlap", type=int, default=120)

    graph_parser = subparsers.add_parser(
        "build-graph",
        help="Extract entities and relations into a local SQLite graph",
    )
    graph_parser.add_argument("--chunks", type=Path, required=True)
    graph_parser.add_argument("--graph-db", type=Path, required=True)
    graph_parser.add_argument("--recreate", action="store_true")

    graph_export_parser = subparsers.add_parser(
        "graph-export",
        help="Export the SQLite graph as Neo4j Cypher",
    )
    graph_export_parser.add_argument("--graph-db", type=Path, required=True)
    graph_export_parser.add_argument("--output", type=Path, required=True)

    neo4j_search_parser = subparsers.add_parser(
        "neo4j-search", help="Search a Neo4j graph backend"
    )
    neo4j_search_parser.add_argument("--question", required=True)
    neo4j_search_parser.add_argument("--limit", type=int, default=5)

    neo4j_import_parser = subparsers.add_parser(
        "neo4j-import", help="Import an exported Cypher file into Neo4j"
    )
    neo4j_import_parser.add_argument("--cypher", type=Path, required=True)

    lightrag_search_parser = subparsers.add_parser(
        "lightrag-search", help="Search a LightRAG Server"
    )
    lightrag_search_parser.add_argument("--question", required=True)
    lightrag_search_parser.add_argument("--limit", type=int, default=5)

    search_parser = subparsers.add_parser("search", help="Search the Milvus Lite vector index")
    search_parser.add_argument("--uri", type=Path, required=True)
    search_parser.add_argument("--collection", default="evidencebase_chunks")
    search_parser.add_argument("--limit", type=int, default=5)
    query_group = search_parser.add_mutually_exclusive_group(required=True)
    query_group.add_argument("--query")
    query_group.add_argument("--query-file", type=Path)

    ask_parser = subparsers.add_parser("ask", help="Answer a question with retrieved evidence")
    ask_parser.add_argument(
        "--strategy",
        choices=["dense", "hybrid", "rerank", "graph", "adaptive"],
        default="dense",
        help="Retrieval strategy used before generation",
    )
    ask_parser.add_argument(
        "--chunks",
        type=Path,
        help="Chunk JSONL required by hybrid, rerank, adaptive and graph strategies",
    )
    ask_parser.add_argument(
        "--rewrite",
        choices=["original", "multi-query", "step-back", "auto", "decompose"],
        default="original",
        help="Query rewriting strategy used before retrieval",
    )
    ask_parser.add_argument("--document-id")
    ask_parser.add_argument("--context-bytes", type=int, help="Compact evidence to this UTF-8 byte budget")
    ask_parser.add_argument("--uri", type=Path)
    ask_parser.add_argument(
        "--graph-db",
        type=Path,
        help="SQLite graph database required by the graph strategy",
    )
    ask_parser.add_argument("--collection", default="evidencebase_chunks")
    ask_parser.add_argument("--limit", type=int, default=5)
    ask_parser.add_argument("--candidate-limit", type=int, default=10)
    ask_parser.add_argument("--rrf-k", type=int, default=60)
    ask_query_group = ask_parser.add_mutually_exclusive_group(required=True)
    ask_query_group.add_argument("--question")
    ask_query_group.add_argument("--question-file", type=Path)

    hybrid_parser = subparsers.add_parser(
        "hybrid-search", help="Search with dense retrieval and BM25 fusion"
    )
    hybrid_parser.add_argument("--chunks", type=Path, required=True)
    hybrid_parser.add_argument("--uri", type=Path, required=True)
    hybrid_parser.add_argument("--collection", default="evidencebase_chunks")
    hybrid_parser.add_argument("--limit", type=int, default=5)
    hybrid_parser.add_argument("--rrf-k", type=int, default=60)
    hybrid_query_group = hybrid_parser.add_mutually_exclusive_group(required=True)
    hybrid_query_group.add_argument("--query")
    hybrid_query_group.add_argument("--query-file", type=Path)

    rerank_parser = subparsers.add_parser(
        "rerank-search", help="Rerank hybrid retrieval candidates with Qwen"
    )
    rerank_parser.add_argument("--chunks", type=Path, required=True)
    rerank_parser.add_argument("--uri", type=Path, required=True)
    rerank_parser.add_argument("--collection", default="evidencebase_chunks")
    rerank_parser.add_argument("--limit", type=int, default=5)
    rerank_parser.add_argument("--candidate-limit", type=int, default=10)
    rerank_parser.add_argument("--rrf-k", type=int, default=60)
    rerank_query_group = rerank_parser.add_mutually_exclusive_group(required=True)
    rerank_query_group.add_argument("--query")
    rerank_query_group.add_argument("--query-file", type=Path)

    graph_search_parser = subparsers.add_parser(
        "graph-search",
        help="Search graph-linked chunk evidence",
    )
    graph_search_parser.add_argument("--graph-db", type=Path, required=True)
    graph_search_parser.add_argument("--limit", type=int, default=5)
    graph_query_group = graph_search_parser.add_mutually_exclusive_group(required=True)
    graph_query_group.add_argument("--question")
    graph_query_group.add_argument("--question-file", type=Path)

    eval_parser = subparsers.add_parser(
        "evaluate-retrieval", help="Compare dense and hybrid retrieval recall"
    )
    eval_parser.add_argument("--questions", type=Path, required=True)
    eval_parser.add_argument("--chunks", type=Path, required=True)
    eval_parser.add_argument("--uri", type=Path, required=True)
    eval_parser.add_argument("--collection", default="evidencebase_chunks")
    eval_parser.add_argument("--output", type=Path, required=True)
    eval_parser.add_argument("--top-k", type=int, default=5)
    eval_parser.add_argument("--rrf-k", type=int, default=60)
    eval_parser.add_argument("--with-rerank", action="store_true")
    eval_parser.add_argument(
        "--rewrite",
        choices=["original", "multi-query", "step-back", "auto", "decompose"],
        default="original",
        help="Query rewriting strategy used during evaluation",
    )

    answer_eval_parser = subparsers.add_parser(
        "evaluate-answers",
        help="Evaluate generated answers and their citations",
    )
    answer_eval_parser.add_argument("--questions", type=Path, required=True)
    answer_eval_parser.add_argument("--chunks", type=Path, required=True)
    answer_eval_parser.add_argument("--uri", type=Path)
    answer_eval_parser.add_argument("--graph-db", type=Path)
    answer_eval_parser.add_argument("--collection", default="evidencebase_chunks")
    answer_eval_parser.add_argument("--output", type=Path, required=True)
    answer_eval_parser.add_argument(
        "--strategy",
        choices=["dense", "hybrid", "rerank", "graph", "adaptive"],
        default="hybrid",
    )
    answer_eval_parser.add_argument(
        "--rewrite",
        choices=["original", "multi-query", "step-back", "auto", "decompose"],
        default="original",
    )
    answer_eval_parser.add_argument("--limit", type=int, default=5)
    answer_eval_parser.add_argument("--candidate-limit", type=int, default=10)
    answer_eval_parser.add_argument("--rrf-k", type=int, default=60)
    answer_eval_parser.add_argument("--with-judge", action="store_true")

    graph_eval_parser = subparsers.add_parser(
        "evaluate-graph",
        help="Evaluate graph retrieval recall against labeled questions",
    )
    graph_eval_parser.add_argument("--questions", type=Path, required=True)
    graph_eval_parser.add_argument("--graph-db", type=Path, required=True)
    graph_eval_parser.add_argument("--chunks", type=Path)
    graph_eval_parser.add_argument("--uri", type=Path)
    graph_eval_parser.add_argument("--output", type=Path, required=True)
    graph_eval_parser.add_argument("--top-k", type=int, default=5)

    graph_compare_parser = subparsers.add_parser(
        "evaluate-graph-backends",
        help="Compare SQLite and Neo4j graph retrieval",
    )
    graph_compare_parser.add_argument("--questions", type=Path, required=True)
    graph_compare_parser.add_argument("--graph-db", type=Path, required=True)
    graph_compare_parser.add_argument("--output", type=Path, required=True)
    graph_compare_parser.add_argument("--top-k", type=int, default=5)

    lightrag_eval_parser = subparsers.add_parser(
        "evaluate-lightrag", help="Compare SQLite graph retrieval with LightRAG"
    )
    lightrag_eval_parser.add_argument("--questions", type=Path, required=True)
    lightrag_eval_parser.add_argument("--graph-db", type=Path, required=True)
    lightrag_eval_parser.add_argument("--chunks", type=Path, required=True)
    lightrag_eval_parser.add_argument("--output", type=Path, required=True)
    lightrag_eval_parser.add_argument("--top-k", type=int, default=5)

    summarize_parser = subparsers.add_parser(
        "summarize-backends", help="Summarize completed backend reports"
    )
    summarize_parser.add_argument("--sqlite", type=Path, required=True)
    summarize_parser.add_argument("--neo4j", type=Path, required=True)
    summarize_parser.add_argument("--lightrag", type=Path, required=True)
    summarize_parser.add_argument("--output", type=Path, required=True)

    answer_backend_parser = subparsers.add_parser(
        "evaluate-backend-answers",
        help="Compare generated answers from SQLite, Neo4j, and LightRAG",
    )
    answer_backend_parser.add_argument("--questions", type=Path, required=True)
    answer_backend_parser.add_argument("--chunks", type=Path, required=True)
    answer_backend_parser.add_argument("--graph-db", type=Path, required=True)
    answer_backend_parser.add_argument("--output", type=Path, required=True)
    answer_backend_parser.add_argument("--limit", type=int, default=5)

    answer_summary_parser = subparsers.add_parser(
        "summarize-answer-reports",
        help="Summarize completed answer-level backend reports",
    )
    answer_summary_parser.add_argument("--sqlite", type=Path, required=True)
    answer_summary_parser.add_argument("--neo4j", type=Path, required=True)
    answer_summary_parser.add_argument("--lightrag", type=Path, required=True)
    answer_summary_parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "ingest":
        count = ingest_manifest(
            args.manifest,
            args.output,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
        )
        print(f"chunks_written={count}")
    elif args.command == "index":
        count = build_vector_index(
            chunks_path=args.chunks,
            uri=args.uri,
            collection_name=args.collection,
            recreate=args.recreate,
        )
        print(f"vectors_inserted={count}")
    elif args.command == "sync":
        result = sync_index(
            manifest_path=args.manifest,
            chunks_path=args.chunks,
            uri=args.uri,
            collection_name=args.collection,
            state_path=args.state,
            dry_run=args.dry_run,
            graph_db=args.graph_db,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "build-graph":
        result = build_graph(
            chunks_path=args.chunks,
            graph_db=args.graph_db,
            recreate=args.recreate,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "graph-export":
        result = export_neo4j_cypher(args.graph_db, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "neo4j-search":
        index = Neo4jGraphIndex.from_env()
        try:
            hits = index.search(
                args.question,
                planner=QwenGraphQueryPlanner.from_env(),
                limit=args.limit,
            )
        finally:
            index.close()
        for hit in hits:
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "neo4j-import":
        index = Neo4jGraphIndex.from_env()
        try:
            statement_count = import_neo4j_cypher(args.cypher, index)
        finally:
            index.close()
        print(f"statements_imported={statement_count}")
    elif args.command == "lightrag-search":
        index = LightRAGHttpIndex.from_env()
        for hit in index.search(args.question, limit=args.limit):
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "search":
        from evidencebase.embeddings import QwenEmbeddingProvider
        from evidencebase.indexing.vector_index import MilvusVectorIndex

        query = (
            args.query
            if args.query is not None
            else args.query_file.read_text(encoding="utf-8").strip()
        )
        provider = QwenEmbeddingProvider.from_env()
        index = MilvusVectorIndex(
            uri=args.uri,
            collection_name=args.collection,
            dimension=provider.dimensions,
        )
        hits = index.search(provider.embed_query(query), limit=args.limit)
        for hit in hits:
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "ask":
        question = (
            args.question
            if args.question is not None
            else args.question_file.read_text(encoding="utf-8").strip()
        )
        trace = {}
        answer, hits, retrieval_queries = answer_question_with_trace(
            context_bytes=args.context_bytes, trace=trace,
            question=question,
            document_id=args.document_id,
            uri=args.uri,
            collection_name=args.collection,
            limit=args.limit,
            strategy=args.strategy,
            chunks_path=args.chunks,
            graph_db=args.graph_db,
            rrf_k=args.rrf_k,
            candidate_limit=args.candidate_limit,
            rewrite_strategy=args.rewrite,
        )
        result = {
            "question": question,
            "answer": answer,
            "generation": trace,
            "retrieval_strategy": args.strategy,
            "route": hits[0].get("route", args.strategy) if hits else None,
            "rewrite_strategy": args.rewrite,
            "retrieval_queries": retrieval_queries,
            "citations": [hit["entity"]["chunk_id"] for hit in hits],
        }
        print(json.dumps(result, ensure_ascii=True))
    elif args.command == "graph-search":
        question = (
            args.question
            if args.question is not None
            else args.question_file.read_text(encoding="utf-8").strip()
        )
        index = SQLiteGraphIndex(args.graph_db)
        hits = index.search(
            question,
            planner=QwenGraphQueryPlanner.from_env(),
            limit=args.limit,
        )
        index.close()
        for hit in hits:
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "hybrid-search":
        from evidencebase.embeddings import QwenEmbeddingProvider
        from evidencebase.indexing.vector_index import MilvusVectorIndex

        query = (
            args.query
            if args.query is not None
            else args.query_file.read_text(encoding="utf-8").strip()
        )
        provider = QwenEmbeddingProvider.from_env()
        retriever = HybridRetriever(
            embedding_provider=provider,
            vector_index=MilvusVectorIndex(
                uri=args.uri,
                collection_name=args.collection,
                dimension=provider.dimensions,
            ),
            keyword_index=BM25KeywordIndex(load_chunks(args.chunks)),
        )
        for hit in retriever.search(query, limit=args.limit, rrf_k=args.rrf_k):
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "rerank-search":
        from evidencebase.embeddings import QwenEmbeddingProvider
        from evidencebase.indexing.vector_index import MilvusVectorIndex

        query = (
            args.query
            if args.query is not None
            else args.query_file.read_text(encoding="utf-8").strip()
        )
        provider = QwenEmbeddingProvider.from_env()
        retriever = HybridRetriever(
            embedding_provider=provider,
            vector_index=MilvusVectorIndex(
                uri=args.uri,
                collection_name=args.collection,
                dimension=provider.dimensions,
            ),
            keyword_index=BM25KeywordIndex(load_chunks(args.chunks)),
        )
        for hit in retriever.search_with_rerank(
            query,
            limit=args.limit,
            candidate_limit=args.candidate_limit,
            rrf_k=args.rrf_k,
        ):
            print(json.dumps(hit, ensure_ascii=True))
    elif args.command == "evaluate-retrieval":
        report = evaluate_retrieval(
            questions_path=args.questions,
            chunks_path=args.chunks,
            uri=args.uri,
            collection_name=args.collection,
            top_k=args.top_k,
            rrf_k=args.rrf_k,
            with_rerank=args.with_rerank,
            rewrite_strategy=args.rewrite,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            "question_count="
            f"{report['question_count']} "
            "dense_recall_at_k="
            f"{report['dense']['recall_at_k']:.4f} "
            "hybrid_recall_at_k="
            f"{report['hybrid']['recall_at_k']:.4f}"
        )
        if "rerank" in report:
            print(
                "rerank_recall_at_k="
                f"{report['rerank']['recall_at_k']:.4f} "
                "rerank_mean_ms="
                f"{report['latency_ms']['rerank_mean']:.2f}"
            )
        print(
            "rewrite_strategy="
            f"{report['rewrite']['strategy']} "
            "rewrite_query_count_mean="
            f"{report['rewrite']['query_count_mean']:.2f} "
            "rewrite_mean_ms="
            f"{report['latency_ms']['rewrite_mean']:.2f}"
        )
    elif args.command == "evaluate-answers":
        report = evaluate_answers(
            questions_path=args.questions,
            chunks_path=args.chunks,
            uri=args.uri,
            collection_name=args.collection,
            strategy=args.strategy,
            graph_db=args.graph_db,
            rewrite_strategy=args.rewrite,
            limit=args.limit,
            candidate_limit=args.candidate_limit,
            rrf_k=args.rrf_k,
            with_judge=args.with_judge,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        metrics = report["metrics"]
        print("refusal=", metrics["refusal"])
        if metrics["answer_point_coverage_mean"] is None:
            return
        print(
            "question_count="
            f"{report['question_count']} "
            "answer_point_coverage="
            f"{metrics['answer_point_coverage_mean']:.4f} "
            "citation_presence="
            f"{metrics['citation_presence']:.4f} "
            "citation_precision="
            f"{metrics['citation_precision_mean']:.4f}"
        )
        if "judge" in report:
            print(
                "judge_valid_count="
                f"{report['judge']['valid_count']} "
                "judge_faithfulness_mean="
                f"{report['judge'].get('faithfulness_mean', 0.0):.2f}"
            )
    elif args.command == "evaluate-graph":
        report = evaluate_graph(
            questions_path=args.questions,
            graph_db=args.graph_db,
            top_k=args.top_k,
            chunks_path=args.chunks,
            uri=args.uri,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            "question_count="
            f"{report['question_count']} "
            "graph_recall_at_k="
            f"{report['graph']['recall_at_k']:.4f} "
            "graph_mean_ms="
            f"{report['latency_ms']['graph_mean']:.2f}"
        )
        if "graph_augmented" in report:
            print(
                "graph_augmented_recall_at_k="
                f"{report['graph_augmented']['recall_at_k']:.4f}"
            )
    elif args.command == "evaluate-graph-backends":
        neo4j_index = Neo4jGraphIndex.from_env()
        try:
            report = evaluate_graph_backends(
                questions_path=args.questions,
                sqlite_graph_db=args.graph_db,
                neo4j_index=neo4j_index,
                top_k=args.top_k,
            )
        except Exception:
            neo4j_index.close()
            raise
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            "sqlite_recall_at_k="
            f"{report['backends']['sqlite']['recall_at_k']:.4f} "
            "neo4j_recall_at_k="
            f"{report['backends']['neo4j']['recall_at_k']:.4f} "
            "same_hit_count="
            f"{report['agreement']['same_hit_count']}"
        )
    elif args.command == "evaluate-lightrag":
        report = evaluate_graph_backends(
            questions_path=args.questions,
            sqlite_graph_db=args.graph_db,
            neo4j_index=LightRAGHttpIndex.from_env(args.chunks),
            top_k=args.top_k,
            secondary_name="lightrag",
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            "sqlite_recall_at_k="
            f"{report['backends']['sqlite']['recall_at_k']:.4f} "
            "lightrag_recall_at_k="
            f"{report['backends']['lightrag']['recall_at_k']:.4f}"
        )
    elif args.command == "summarize-backends":
        report = summarize_backend_reports(
            {
                "sqlite": args.sqlite,
                "neo4j": args.neo4j,
                "lightrag": args.lightrag,
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(
            "best_recall_backend="
            f"{report['best_recall_backend']} "
            "fastest_backend="
            f"{report['fastest_backend']}"
        )
    elif args.command == "evaluate-backend-answers":
        from evidencebase.evaluation.answer_eval import evaluate_backend_answers

        neo4j_index = Neo4jGraphIndex.from_env()
        lightrag_index = LightRAGHttpIndex.from_env(args.chunks)
        sqlite_index = SQLiteGraphIndex(args.graph_db)
        try:
            report = evaluate_backend_answers(
                questions_path=args.questions,
                chunks_path=args.chunks,
                backends={
                    "sqlite": sqlite_index,
                    "neo4j": neo4j_index,
                    "lightrag": lightrag_index,
                },
                answer_provider=QwenChatProvider.from_env(),
                planner=QwenGraphQueryPlanner.from_env(),
                limit=args.limit,
            )
        finally:
            sqlite_index.close()
            neo4j_index.close()
            lightrag_index.close()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"question_count={report['question_count']}")
    elif args.command == "summarize-answer-reports":
        report = summarize_answer_reports(
            {"sqlite": args.sqlite, "neo4j": args.neo4j, "lightrag": args.lightrag}
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"best_answer_coverage_backend={report['best_answer_coverage_backend']}")


if __name__ == "__main__":
    main()
