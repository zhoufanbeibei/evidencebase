from fastapi.testclient import TestClient

import evidencebase.api as api


def test_health_endpoint() -> None:
    response = TestClient(api.app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ask_endpoint_returns_trace(monkeypatch) -> None:
    def fake_answer(**kwargs):
        return (
            "grounded answer",
            [
                {
                    "entity": {
                        "chunk_id": "doc-0001",
                        "title": "Test",
                        "source_url": "https://example.com",
                        "text": "Evidence",
                    }
                }
            ],
            [kwargs["question"]],
        )

    monkeypatch.setattr(api, "answer_question_with_trace", fake_answer)
    response = TestClient(api.app).post(
        "/ask",
        json={"question": "What is RAG?", "strategy": "graph"},
    )

    assert response.status_code == 200
    assert response.json()["citations"] == ["doc-0001"]
    assert response.json()["retrieval_strategy"] == "graph"
    metrics = TestClient(api.app).get("/metrics")
    assert metrics.status_code == 200
    assert any(item["strategy"] == "graph" for item in metrics.json()["strategies"])


def test_ask_endpoint_rejects_empty_question() -> None:
    response = TestClient(api.app).post("/ask", json={"question": ""})

    assert response.status_code == 422
