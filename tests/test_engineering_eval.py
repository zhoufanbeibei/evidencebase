from pathlib import Path

import pytest

from evidencebase.evaluation.answer_eval import _aggregate_rule_metrics
from evidencebase.evaluation.retrieval_eval import load_questions, validate_labels


def test_candidate_splits_and_probe():
    root = Path("data/eval")
    dev = load_questions(root / "engineering_dev.jsonl")
    test = load_questions(root / "engineering_test.jsonl")
    assert (len(dev), len(test)) == (160, 40)
    for field in ("id", "question"):
        assert len({q[field] for q in dev + test}) == 200
    dev_docs = {doc for q in dev for doc in q["expected_source_ids"]}
    assert dev_docs.isdisjoint(doc for q in test for doc in q["expected_source_ids"])
    for rows, split in [(dev, "dev"), (test, "test")]:
        assert all(q["split"] == split for q in rows)
        assert len({q["question_type"] for q in rows}) == 7
        for q in rows:
            size = len(q["expected_source_ids"])
            assert size == len(q["answer_points"]) == len(q["evidence_chunk_ids"])
            assert bool(size) == q["must_cite"]
    probe = load_questions(root / "refusal_probe.jsonl")
    assert len(probe) == 26 and all(q in dev for q in probe)
    assert sum(not q["must_cite"] for q in probe) == 20


def test_validate_evidence():
    chunks = [{"document_id": "d", "chunk_id": "c", "text": "example"}]
    q = dict(id="q", question_type="single_hop", expected_source_ids=["d"],
             answer_points=["example"], evidence_chunk_ids=["c"])
    validate_labels([q], chunks)
    for bad in [dict(expected_source_ids=["other"]), dict(answer_points=["wrong"]),
                dict(evidence_chunk_ids=[]), dict(question_type="unanswerable")]:
        with pytest.raises(ValueError):
            validate_labels([q | bad], chunks)
    with pytest.raises(ValueError):
        validate_labels([q, q], chunks)


def test_refusal_scoring_excludes_negatives_from_coverage():
    cases = [dict(expected_source_ids=[], answer=text) for text in
             ["知识库中没有足够的证据。", "知识库中没有关于本机的记录。", "42"]]
    assert _aggregate_rule_metrics(cases)["answer_point_coverage_mean"] is None
    cases.append(dict(expected_source_ids=["d"], answer="证据不足", must_cite=True,
                      answer_point_coverage=0.5, retrieved_source_hit=True, citation_present=False,
                      citation_precision=0, citation_source_recall=0))
    metrics = _aggregate_rule_metrics(cases)
    assert metrics["answer_point_coverage_mean"] == 0.5
    assert metrics["refusal"]["refusal_rate"] == 2 / 3
    assert metrics["refusal"]["false_refusal_rate"] == 1
    assert cases[0]["answer_point_coverage"] is None
