from evidencebase.evaluation.ranking import source_scores, summarize


def test_duplicates_and_missing_sources():
    row = source_scores(["c", "a", "a", "b"], {"a", "b"}, 3)
    assert row["hit_at_k"] == 1 and row["recall_at_k"] == 0.5
    assert row["all_sources"] == 0 and row["precision_at_k"] == 1 / 3
    assert 0 < row["ndcg_at_k"] < 1
    assert summarize([row, source_scores([], set(), 3)])["mrr"] == 0.5


def test_ideal_and_unanswerable():
    assert source_scores(["a", "b"], {"a", "b"}, 2)["ndcg_at_k"] == 1
    assert summarize([None]) == {"scored": 0}
