from threading import Barrier

from evidencebase.query_rewriting import QwenQueryRewriter
from evidencebase.retrieval.fusion import fuse_queries, search_branches


def test_decompose_routes_without_llm():
    rewrite = QwenQueryRewriter(None).rewrite
    for question in ["如何配置 FastAPI？", "How does https://example.com?q=5 work?", "A？A？"]:
        assert rewrite(question, "decompose") == [question]
    assert rewrite("如何启动？另外，怎么测试？", "decompose") == ["如何启动", "怎么测试"]
    assert rewrite("标签用什么参数，而流式数据如何返回？", "decompose") == [
        "标签用什么参数", "流式数据如何返回"]
    assert rewrite("A？B？C？D？", "decompose") == ["A？B？C？D？"]


def test_parallel_search_preserves_branch_order():
    barrier = Barrier(2, timeout=5)

    def search(value):
        barrier.wait()
        return value

    assert search_branches(search, [1, 2], "decompose") == [1, 2]


def test_balanced_fusion_skips_duplicates_and_exhausted_lists():
    rows = [[{"chunk_id": key} for key in keys] for keys in ["abc", "ad"]]
    assert [r["chunk_id"] for r in fuse_queries(rows, 3, 60, "decompose")] == ["a", "d", "b"]
    assert fuse_queries([rows[0]], 1, 60, "decompose") == rows[0][:1]


def test_question_path_batches_and_reranks_against_original(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    import evidencebase.query as module

    question = "如何启动？另外，怎么测试？"
    batches = []

    def embed(parts):
        batches.append(parts)
        return [[1], [2]]

    def search(vector, limit):
        key = str(vector[0])
        entity = dict(text=key, chunk_id=key, title="doc", source_url="local")
        return [dict(chunk_id=key, entity=entity)]

    def rank(query, hits, top_n):
        assert query == question
        assert [hit["chunk_id"] for hit in hits] == ["1", "2"]
        return hits[:top_n]

    provider = SimpleNamespace(dimensions=1, embed_documents=embed)
    monkeypatch.setattr(module.QwenEmbeddingProvider, "from_env", lambda: provider)
    monkeypatch.setattr(module, "MilvusVectorIndex", lambda *args: SimpleNamespace(search=search))
    monkeypatch.setattr(module, "load_chunks", lambda path: [])
    monkeypatch.setattr(module, "BM25KeywordIndex", lambda rows: SimpleNamespace(search=lambda *a, **k: []))
    monkeypatch.setattr(module.QwenReranker, "from_env", lambda: SimpleNamespace(rerank=rank))
    chat = SimpleNamespace(answer=lambda q, context: context)
    monkeypatch.setattr(module.QwenChatProvider, "from_env", lambda: chat)
    answer, hits, queries = module.answer_question_with_trace(
        question, Path("index.db"), "test", strategy="rerank", rewrite_strategy="decompose",
        chunks_path=Path("chunks"), limit=2,
    )
    assert batches == [queries] == [["如何启动", "怎么测试"]]
    assert len(hits) == 2 and "chunk_id: 2" in answer
