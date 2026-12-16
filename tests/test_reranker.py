import requests

from evidencebase.retrieval.reranker import QwenReranker


class FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "results": [
                {"index": 1, "relevance_score": 0.9},
                {"index": 0, "relevance_score": 0.4},
            ]
        }


def test_qwen_reranker_maps_api_order(monkeypatch) -> None:
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: FakeResponse())
    reranker = QwenReranker("key", "https://example.com", "qwen3-rerank")
    results = [
        {"chunk_id": "a", "entity": {"text": "first"}},
        {"chunk_id": "b", "entity": {"text": "second"}},
    ]

    ranked = reranker.rerank("query", results, top_n=2)

    assert [item["chunk_id"] for item in ranked] == ["b", "a"]
    assert ranked[0]["rerank_score"] == 0.9
