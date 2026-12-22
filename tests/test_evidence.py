from evidencebase.context import extract_citation_ids
from evidencebase.evaluation.ranking import evidence_scores, missing_evidence


def test_markdown_citations():
    text = """[1] [chunk_id: good-01] [other](https://example.org)
~~~ini
[mypy]
[pydantic-mypy]
~~~
```python
uvicorn[standard]
errors()[0]
```
``code [item]`` [unknown-02] [good-01]
"""
    assert extract_citation_ids(text) == ["1", "good-01", "unknown-02"]


def test_evidence_matches_only_marked_blocks_once():
    q = {"expected_source_ids": ["A", "B"], "evidence_chunk_ids": ["A-1", "B-1"],
         "alternatives": {"A": ["C-1"]}}
    score = evidence_scores(["C-1", "A-1", "B-2", "C-2", "B-3", "B-1"], q)
    assert score["recall_at_k"] == 0.5
    assert score["precision_at_k"] == 0.2
    assert missing_evidence(["C-1", "B-2"], q) == ["B-1"]
    assert evidence_scores(["B-1", "A-1"], q)["all_sources"] == 1
