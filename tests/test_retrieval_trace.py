from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import evidencebase.api as api
import evidencebase.query as q


@pytest.fixture
def providers(monkeypatch):
    rows = [dict(chunk_id=k, document_id=k, title=k, source_url=k, text=k * 30) for k in "ab"]
    embed = SimpleNamespace(dimensions=1, model="embed", total_tokens=7,
                            embed_query=lambda x: [0], embed_documents=lambda xs: [[i] for i in range(len(xs))])
    index = Mock()
    index.search.side_effect = lambda v, limit: [
        dict(chunk_id=r["chunk_id"], entity=r, distance=0.9 - i * 0.1)
        for i, r in enumerate(rows if not v[0] else rows[::-1])]
    chat = Mock(last_usage=dict(model="chat", input_tokens=45, output_tokens=3))
    chat.answer.return_value = "answer [b] [unknown]"
    rank = Mock(model="rank", last_tokens=21)
    rank.rerank.side_effect = lambda question, hits, top_n: [
        dict(h, rerank_score=1.0 - i * 0.5) for i, h in enumerate(hits[::-1][:top_n])]
    monkeypatch.setattr(q, "load_chunks", lambda path: rows)
    monkeypatch.setattr(q, "MilvusVectorIndex", lambda *args: index)
    monkeypatch.setattr(q.QwenEmbeddingProvider, "from_env", lambda: embed)
    monkeypatch.setattr(q.QwenChatProvider, "from_env", lambda: chat)
    monkeypatch.setattr(q.QwenReranker, "from_env", lambda: rank)
    return index, chat, rank


def test_ranked_trace_is_passive_and_exact(providers):
    index, chat, rank = providers
    args = dict(question="test", uri=Path("test"), collection_name="x", strategy="rerank",
                chunks_path=Path("test"), limit=1, candidate_limit=2, context_bytes=60)
    details, trace = {}, {}
    result = q.answer_question_with_trace(**args, details=details, trace=trace)
    assert index.search.call_count == rank.rerank.call_count == chat.answer.call_count == 1
    assert details["context"] == chat.answer.call_args.args[1]
    assert trace["outside_context"] == ["unknown"]
    assert details["branches"][0]["dense"][0] == {"id": "a", "score": 0.9}
    assert details["branches"][0]["bm25"][0]["score"] == 0
    assert details["candidates"][0]["id"] == "a"
    assert details["reranked"] == [{"id": "b", "score": 1.0}]
    assert details["usage"]["rerank"]["tokens"] == 21
    assert result == q.answer_question_with_trace(**args)


def test_adaptive_parallel_order_and_api_opt_in(providers):
    client = TestClient(api.app)
    data = {"question": "what first? what second?", "strategy": "adaptive", "limit": 1}
    body = client.post("/ask", json={**data, "details": True}).json()
    details = body["details"]
    assert [b["dense"][0]["id"] for b in details["branches"]] == ["a", "b"]
    assert [b["query"] for b in details["branches"]] == body["retrieval_queries"]
    assert details["merge"] == "round_robin"
    assert len(details["reranked"]) == 2 and len(body["hits"]) == 1
    assert "details" not in client.post("/ask", json=data).json()


def test_graph_branch_keeps_paths(providers, monkeypatch):
    graph = Mock()
    graph.search.return_value = [dict(chunk_id="g", score=3, graph_entities=["node"],
                                      graph_relations=[{"type": "uses"}],
                                      entity=dict(chunk_id="g", title="g", text="graph", source_url="g"))]
    monkeypatch.setattr(q, "SQLiteGraphIndex", lambda path: graph)
    monkeypatch.setattr(q.QwenGraphQueryPlanner, "from_env", lambda: Mock(chat_provider=Mock(last_usage={})))
    details = {}
    q.answer_question_with_trace("test", Path("db"), "test", strategy="graph",
                                 graph_db=Path("graph"), chunks_path=Path("chunks"), details=details)
    branch = details["branches"][0]
    assert branch["graph"][0]["graph_entities"] == ["node"]
    assert branch["graph"][0]["graph_relations"] == [{"type": "uses"}]
    assert details["sources"]["g"]["text"] == "graph"
    assert "graph_rrf" in branch


def test_trace_tabs_preserve_answer_without_extra_calls(providers, tmp_path, monkeypatch):
    import requests
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EVIDENCEBASE_LOG_DB", str(tmp_path / "log.db"))
    monkeypatch.setenv("EVIDENCEBASE_API_URL", "http://test")
    client = TestClient(api.app)
    monkeypatch.setattr(requests, "post", lambda url, json, timeout: client.post("/ask", json=json))
    app = AppTest.from_file(str(Path("src/evidencebase/ui.py").resolve()), default_timeout=20).run()
    app.text_area[0].set_value("test").run()
    app.button[0].click().run()
    app.run()
    assert not app.exception and not app.error
    assert len(app.tabs) == 4
    assert any("unknown" in w.value for w in app.warning)
    assert providers[1].answer.call_count == 1
    app.text_area[0].set_value("other").run()
    assert not app.tabs


def test_empty_adaptive_route_and_usage(providers):
    providers[0].search.side_effect = lambda *a, **k: []
    body = TestClient(api.app).post("/ask", json=dict(
        question="test", strategy="adaptive", details=True)).json()
    assert body["details"]["route"] == "dense"
    assert body["details"]["usage"]["embed"]["tokens"] == 7
    assert body["details"]["context"] == ""
    assert not body["details"]["candidates"]
    assert not providers[2].rerank.called
