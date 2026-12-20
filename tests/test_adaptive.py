from evidencebase.retrieval.adaptive import plan
from evidencebase.evaluation.ranking import cover
from evidencebase.evaluation.answer_eval import _p95


def test_routes_preserve_independent_queries():
    assert plan("FastAPI 如何启动？") == ("dense", ["FastAPI 如何启动？"])
    assert plan("FastAPI 如何启动？如何测试？") == (
        "rerank", ["FastAPI 如何启动", "如何测试"])
    assert plan("FastAPI 如何启动？Django 如何测试？")[1][-1] == "Django 如何测试"
    assert plan("FastAPI 如何启动？", "doc")[0] == "hybrid"
    assert plan("配置如下；参数是什么？")[0] == "dense"


def test_protect_one_per_branch_without_reordering_survivors():
    hits = [{"chunk_id": k} for k in "abcd"]
    assert cover(hits, [[hits[0]], [hits[3]]], 3) == [hits[0], hits[1], hits[3]]
    assert cover(hits, [[hits[0]], [hits[0]]], 2) == hits[:2]
    assert cover(hits, [[hits[2]], [hits[3]]], 1) == hits[:1]


def test_p95_small_sample():
    assert _p95([1, 2, 8]) == 8


def test_adaptive_replay_matches_report():
    import json
    from pathlib import Path

    report = json.loads(Path("experiments/ranking/phase31_adaptive.json").read_text("utf8"))
    questions = [json.loads(line) for line in Path("data/eval/engineering_dev_v2.jsonl")
                 .read_text("utf8").splitlines()]
    positives = [q for q in questions if q["expected_source_ids"]]
    for q, case in zip(positives, report["cases"], strict=True):
        assert case["id"] == q["id"]
        assert plan(q["question"]) == (case["route"], case["queries"])
        assert len(set(case["adaptive_chunks"])) == report["top_k"]
        if case["route"] == "dense":
            assert case["rerank_tokens"] == 0
    assert sum(c["rerank_tokens"] for c in report["cases"]) == report["rerank_tokens"]


def test_adaptive_dense_skips_keyword_and_reranker(monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    import evidencebase.query as module

    entity = dict(chunk_id="doc-0", title="doc", source_url="local", text="evidence")
    index = SimpleNamespace(search=lambda v, limit: [{"entity": entity}])
    embeddings = SimpleNamespace(dimensions=1, embed_query=lambda q: [0])
    monkeypatch.setattr(module.QwenEmbeddingProvider, "from_env", lambda: embeddings)
    monkeypatch.setattr(module, "MilvusVectorIndex", lambda *args: index)
    monkeypatch.setattr(module, "QwenReranker", None)
    monkeypatch.setattr(module, "BM25KeywordIndex", None)
    monkeypatch.setattr(module.QwenChatProvider, "from_env", lambda: SimpleNamespace(answer=lambda q, c: c))
    _, hits, queries = module.answer_question_with_trace(
        "How to start?", Path("test.db"), "test", strategy="adaptive"
    )
    assert hits[0]["route"] == "dense"
    assert queries == ["How to start?"]
