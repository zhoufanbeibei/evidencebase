from pathlib import Path

import pytest

import evidencebase.query as query_module
from evidencebase.query import build_context
from evidencebase.query import answer_question


def test_build_context_contains_chunk_metadata() -> None:
    context = build_context(
        [
            {
                "entity": {
                    "chunk_id": "doc-0001",
                    "title": "Test",
                    "source_url": "https://example.com",
                    "text": "Evidence text",
                }
            }
        ]
    )

    assert "chunk_id: doc-0001" in context
    assert "Evidence text" in context


def test_answer_question_rejects_hybrid_without_chunks() -> None:
    with pytest.raises(ValueError, match="chunks_path is required"):
        answer_question(
            question="What is RAG?",
            uri=Path("index.db"),
            collection_name="chunks",
            strategy="hybrid",
        )


def test_answer_question_rejects_unknown_strategy() -> None:
    with pytest.raises(ValueError, match="unsupported retrieval strategy"):
        answer_question(
            question="What is RAG?",
            uri=Path("index.db"),
            collection_name="chunks",
            strategy="unknown",  # type: ignore[arg-type]
        )


def test_answer_question_rejects_unknown_rewrite_strategy() -> None:
    with pytest.raises(ValueError, match="unsupported rewrite strategy"):
        answer_question(
            question="What is RAG?",
            uri=Path("index.db"),
            collection_name="chunks",
            rewrite_strategy="unknown",  # type: ignore[arg-type]
        )


def test_answer_question_routes_hybrid_retrieval(monkeypatch) -> None:
    class FakeEmbeddingProvider:
        dimensions = 3

        @classmethod
        def from_env(cls):
            return cls()

    class FakeVectorIndex:
        def __init__(self, uri, collection_name, dimension):
            self.uri = uri
            self.collection_name = collection_name
            self.dimension = dimension

    class FakeRetriever:
        calls = []

        def __init__(self, embedding_provider, vector_index, keyword_index):
            pass

        def search(self, query, limit, rrf_k):
            FakeRetriever.calls.append((query, limit, rrf_k))
            return [
                {
                    "entity": {
                        "chunk_id": "hybrid-0001",
                        "title": "Test",
                        "source_url": "https://example.com",
                        "text": "Hybrid evidence",
                    }
                }
            ]

    class FakeChatProvider:
        @classmethod
        def from_env(cls):
            return cls()

        def answer(self, question, context):
            return f"answer for {question}: {context}"

    monkeypatch.setattr(query_module, "QwenEmbeddingProvider", FakeEmbeddingProvider)
    monkeypatch.setattr(query_module, "MilvusVectorIndex", FakeVectorIndex)
    monkeypatch.setattr(query_module, "BM25KeywordIndex", lambda chunks: chunks)
    monkeypatch.setattr(query_module, "HybridRetriever", FakeRetriever)
    monkeypatch.setattr(query_module, "QwenChatProvider", FakeChatProvider)
    monkeypatch.setattr(query_module, "load_chunks", lambda path: [{"text": "chunk"}])

    answer, hits = answer_question(
        question="How does hybrid retrieval work?",
        uri=Path("index.db"),
        collection_name="chunks",
        limit=2,
        strategy="hybrid",
        chunks_path=Path("chunks.jsonl"),
        rrf_k=42,
    )

    assert "Hybrid evidence" in answer
    assert hits[0]["entity"]["chunk_id"] == "hybrid-0001"
    assert FakeRetriever.calls == [("How does hybrid retrieval work?", 2, 42)]


def test_answer_question_routes_graph_augmented_retrieval(monkeypatch) -> None:
    class FakeEmbeddingProvider:
        dimensions = 3

        @classmethod
        def from_env(cls):
            return cls()

    class FakeVectorIndex:
        def __init__(self, uri, collection_name, dimension):
            pass

    class FakeRetriever:
        def __init__(self, embedding_provider, vector_index, keyword_index):
            pass

        def search(self, query, limit, rrf_k):
            return [
                {
                    "chunk_id": "hybrid-0001",
                    "entity": {
                        "chunk_id": "hybrid-0001",
                        "title": "Hybrid",
                        "source_url": "https://example.com/hybrid",
                        "text": "Hybrid evidence",
                    },
                }
            ]

    class FakeGraphIndex:
        def __init__(self, path):
            pass

        def search(self, question, planner, limit):
            return [
                {
                    "chunk_id": "graph-0001",
                    "entity": {
                        "chunk_id": "graph-0001",
                        "title": "Graph",
                        "source_url": "https://example.com/graph",
                        "text": "Graph evidence",
                    },
                }
            ]

        def close(self):
            pass

    class FakePlanner:
        @classmethod
        def from_env(cls):
            return cls()

    class FakeChatProvider:
        @classmethod
        def from_env(cls):
            return cls()

        def answer(self, question, context):
            return f"answer: {context}"

    monkeypatch.setattr(query_module, "QwenEmbeddingProvider", FakeEmbeddingProvider)
    monkeypatch.setattr(query_module, "MilvusVectorIndex", FakeVectorIndex)
    monkeypatch.setattr(query_module, "BM25KeywordIndex", lambda chunks: chunks)
    monkeypatch.setattr(query_module, "HybridRetriever", FakeRetriever)
    monkeypatch.setattr(query_module, "SQLiteGraphIndex", FakeGraphIndex)
    monkeypatch.setattr(query_module, "QwenGraphQueryPlanner", FakePlanner)
    monkeypatch.setattr(query_module, "QwenChatProvider", FakeChatProvider)
    monkeypatch.setattr(query_module, "load_chunks", lambda path: [{"text": "chunk"}])

    answer, hits = answer_question(
        question="How does graph retrieval help?",
        uri=Path("index.db"),
        collection_name="chunks",
        limit=2,
        strategy="graph",
        chunks_path=Path("chunks.jsonl"),
        graph_db=Path("graph.db"),
    )

    assert "evidence" in answer
    assert {hit["chunk_id"] for hit in hits} == {"hybrid-0001", "graph-0001"}
