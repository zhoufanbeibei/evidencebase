import pytest

from evidencebase.context import compact_context


def hit(key, text, doc="doc"):
    return {"entity": {"chunk_id": key, "document_id": doc, "text": text}}


def test_remove_overlap_and_exact_duplicates_without_mutating_hits():
    shared = "这段相同的原文应当只出现一次。" * 3
    rows = [hit("b", shared + "结束"), hit("a", "开头" + shared), hit("c", shared + "结束")]
    text, ids = compact_context(rows, 1000)
    assert text.count(shared) == 1 and "开头" in text and "结束" in text
    assert ids == ["b", "a"] and rows[1]["entity"]["text"].endswith(shared)


def test_budget_preserves_complete_lines_and_ids():
    text, ids = compact_context([hit("a", "中" * 500 + "\n短句"), hit("b", "another")], 90)
    assert len(text.encode()) <= 90 and ids == ["a", "b"]
    assert "短句" in text and "中" not in text and "chunk_id: b" in text
    with pytest.raises(ValueError):
        compact_context([hit("x", "long")], 2)


def test_no_false_overlap_between_sources():
    shared = "distinct documents can share a passage." * 2
    text, _ = compact_context([hit("a", "first" + shared), hit("b", shared + "last", "other")], 1000)
    assert text.count(shared) == 2


def test_generated_citations_checked_against_sent_chunks(monkeypatch):
    from types import SimpleNamespace
    from evidencebase.query import QwenChatProvider, generate_answer

    chat = SimpleNamespace(last_usage={"input_tokens": 23, "output_tokens": 7},
                           answer=lambda q, c: "A [a] B [b] C [unknown]")
    monkeypatch.setattr(QwenChatProvider, "from_env", lambda: chat)
    trace = {}
    generate_answer("test", [hit("a", "kept"), hit("b", "x" * 200)], 60, trace)
    assert trace["context_ids"] == ["a"]
    assert trace["outside_context"] == ["b", "unknown"]
    assert trace["input_tokens"] == 23 and trace["context_bytes"] <= 60


def test_usage_from_actual_response():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from evidencebase.generation import QwenChatProvider

    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        model="served", usage=SimpleNamespace(prompt_tokens=10, completion_tokens=3),
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
    )
    provider = QwenChatProvider(client, "requested")
    assert provider.answer("a", "b") == "ok"
    assert provider.last_usage == {"model": "served", "input_tokens": 10, "output_tokens": 3}
    client.chat.completions.create.return_value.model = "qwen4-max"
    provider.answer("a", "b")
    assert provider.last_usage["estimated_cny"] == pytest.approx(0.00019)


def test_reject_invalid_api_budget():
    from fastapi.testclient import TestClient
    from evidencebase.api import app

    response = TestClient(app).post("/ask", json={"question": "test", "context_bytes": 0})
    assert response.status_code == 422


def test_markdown_links_are_not_citations():
    from evidencebase.context import extract_citation_ids

    assert extract_citation_ids("[tzdata](https://example.org/) [abc-01]") == ["abc-01"]
