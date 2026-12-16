from evidencebase.evaluation.retrieval_eval import _hit_expected_source


def test_hit_expected_source() -> None:
    results = [{"entity": {"document_id": "doc-1"}}]

    assert _hit_expected_source(results, {"doc-1"}) is True
    assert _hit_expected_source(results, {"doc-2"}) is False
