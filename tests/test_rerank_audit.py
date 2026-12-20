from types import SimpleNamespace

import pytest

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.evaluation.rerank_audit import audit
from evidencebase.retrieval.reranker import QwenReranker


def test_fixed_pool_separates_missing_and_displaced_sources():
    case = dict(id="1", candidate_chunks=["a", "b", "c"], rerank_chunks=["b", "c"],
                expected_source_ids=["A", "C", "D"])
    report = dict(top_k=2, cases=[case])
    sources = {"a": "A", "b": "B", "c": "C"}
    result = audit(report, sources)
    assert result["pool_prefix"]["recall_at_k"] == 1 / 3
    assert result["incomplete"] == [
        {"id": "1", "absent_from_pool": ["D"], "dropped_by_rerank": ["A"]}
    ]
    case["rerank_chunks"] = ["d"]
    with pytest.raises(ValueError, match="outside candidate pool"):
        audit(report, sources)


def test_embedding_usage_is_unknown_if_one_batch_lacks_usage():
    usage = iter([SimpleNamespace(total_tokens=4), SimpleNamespace(total_tokens=7), None])
    client = SimpleNamespace(embeddings=SimpleNamespace(
        create=lambda **kwargs: SimpleNamespace(data=[], usage=next(usage))
    ))
    provider = QwenEmbeddingProvider(client, "model", batch_size=1)
    provider.embed_documents(["a", "b"])
    assert provider.total_tokens == 11
    provider.embed_documents(["c"])
    assert provider.total_tokens is None


def test_rerank_usage_does_not_leak_between_queries(monkeypatch):
    payload = {"usage": {"total_tokens": 17}}
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)
    monkeypatch.setattr("requests.post", lambda *args, **kwargs: response)
    ranker = QwenReranker("test", "http://localhost", "model")
    ranker.rerank("q", [{"entity": {"text": "a"}}], 1)
    assert ranker.last_tokens == 17
    payload.clear()
    ranker.rerank("q", [{"entity": {"text": "b"}}], 1)
    assert ranker.last_tokens is None
