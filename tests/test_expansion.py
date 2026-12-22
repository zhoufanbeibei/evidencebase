import pytest

from evidencebase.expansion import expand, balanced_context


def row(i, doc="a"):
    return dict(document_id=doc, chunk_index=i, chunk_id=f"{doc}-{i}", text=f"段落{i}。")


def test_parent_boundary_and_neighbor_isolation():
    corpus = [row(i) for i in range(6)] + [row(4, "b")]
    hits = [{"entity": row(3)}, {"entity": row(2)}]
    assert [h["entity"]["chunk_id"] for h in expand(hits, corpus, "neighbor")] == [
        "a-3", "a-2", "a-4", "a-1"]
    assert [h["entity"]["chunk_id"] for h in expand(hits, corpus, "parent")] == [
        "a-3", "a-2", "a-0", "a-1"]
    assert len(hits) == 2
    with pytest.raises(ValueError):
        expand(hits, [row(2)], "parent")


def test_budget_dedup_and_late_sentence():
    a, b = row(1), row(2)
    a["text"] = "无关" * 120 + "。\n共享句子。"
    b["text"] = "共享句子。\n目标变量是 config_key。"
    text, ids = balanced_context("config_key", [{"entity": a}, {"entity": b}], 120, 1)
    assert "config_key" in text and text.count("共享句子") == 1
    assert len(text.encode()) <= 120 and "a-2" in ids
    with pytest.raises(ValueError):
        balanced_context("x", [{"entity": a}], 1, 1)


def test_api_expansion_contract(monkeypatch):
    from fastapi.testclient import TestClient
    import evidencebase.api as api

    def fake(**kwargs):
        assert kwargs["expansion"] == "parent"
        assert kwargs["context_bytes"] == 4096
        return "ok", [], ["query"]

    monkeypatch.setattr(api, "answer_question_with_trace", fake)
    client = TestClient(api.app)
    payload = dict(question="query", expansion="parent", context_bytes=4096)
    assert client.post("/ask", json=payload).status_code == 200
    assert client.post("/ask", json=payload | {"expansion": "bad"}).status_code == 422
