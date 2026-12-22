import pytest

from evidencebase.evaluation.answer_eval import fact_matches
from evidencebase.evaluation.rerank_audit import audit
from evidencebase.evaluation.retrieval_eval import validate_labels


def test_equivalent_documents_count_once_in_pool_and_top_k():
    case = dict(id="q", candidate_chunks=["a", "b", "c"], rerank_chunks=["b", "c"],
                expected_source_ids=["A", "C"], source_aliases={"B": "A"})
    result = audit(dict(top_k=2, cases=[case]), {"a": "A", "b": "B", "c": "C"})
    assert result["pool_prefix"]["recall_at_k"] == 0.5
    assert result["source_count_change"] == {"gain": 1}
    assert not result["incomplete"]


def test_fact_groups_preserve_literal_mime_type():
    q = {"facts": [["openapi_tags"], ["application/jsonl"], ["headers", "响应头"]]}
    assert fact_matches("openapi_tags、application/json、响应头", q) == [True, False, True]


def test_alternative_needs_matching_evidence():
    q = dict(id="q", question_type="single_hop", expected_source_ids=["A"],
             answer_points=["answer"], evidence_chunk_ids=["a"], alternatives={"A": ["b"]})
    chunks = [dict(document_id="A", chunk_id="a", text="answer"),
              dict(document_id="B", chunk_id="b", text="wrong")]
    with pytest.raises(ValueError):
        validate_labels([q], chunks)
    chunks[1]["text"] = "answer"
    assert validate_labels([q], chunks)["q"] == {"B": "A"}


def test_prefixed_citations_deduplicate_with_plain_ids():
    from evidencebase.evaluation.answer_eval import extract_citation_ids

    assert extract_citation_ids("`AsyncIterable[Item]` [chunk_id: doc-01] [doc-01] [chunk_id: doc-02]") == ["doc-01", "doc-02"]


def test_revision_only_changes_reviewed_rows_and_keeps_holdout_disjoint():
    from pathlib import Path
    from evidencebase.evaluation.retrieval_eval import load_questions

    root = Path("data/eval")
    old = load_questions(root / "engineering_dev.jsonl")
    new = load_questions(root / "engineering_dev_v2.jsonl")
    assert [q["id"] for q in old] == [q["id"] for q in new]
    assert [b["id"] for a, b in zip(old, new) if a != b] == ["eng083", "eng093", "eng107"]
    test_docs = {doc for q in load_questions(root / "engineering_test.jsonl") for doc in q["expected_source_ids"]}
    for q in new:
        assert test_docs.isdisjoint(q["expected_source_ids"])
        for chunks in q.get("alternatives", {}).values():
            assert test_docs.isdisjoint(k.rsplit("-", 1)[0] for k in chunks)


def test_reviewed_split_preserves_lineage_and_evidence():
    from pathlib import Path
    from evidencebase.evaluation.retrieval_eval import load_questions

    data = Path("data/eval")
    old = load_questions(data / "engineering_dev_v2.jsonl")
    new = load_questions(data / "engineering_dev_v3.jsonl")
    test = load_questions(data / "engineering_test.jsonl")
    assert len(new) == 187
    assert len({q["id"] for q in new + test}) == len({q["question"] for q in new + test}) == 227
    assert sum(q in old for q in new) == 119
    assert sum(not q["expected_source_ids"] for q in new) == 20
    for q in old:
        children = [x for x in new if x["id"].rstrip("ab") == q["id"]]
        assert [x["id"] for x in children] in ([q["id"]], [q["id"] + "a", q["id"] + "b"])
        def anchors(rows):
            return sorted(triple for row in rows for triple in zip(
                row["expected_source_ids"], row["evidence_chunk_ids"], row["answer_points"], strict=True))
        assert anchors(children) == anchors([q])
