from evidencebase.evaluation.answer_eval import answer_point_coverage
from evidencebase.evaluation.answer_eval import extract_citation_ids


def test_extract_citation_ids_deduplicates() -> None:
    assert extract_citation_ids("fact one [doc-0001], fact two [doc-0001] [doc-0002]") == [
        "doc-0001",
        "doc-0002",
    ]


def test_answer_point_coverage_supports_alternatives() -> None:
    answer = "The system can read files and extract text while keeping metadata."

    assert answer_point_coverage(
        answer,
        ["read files", "extract text", "metadata or structure"],
    ) == 1.0


def test_answer_point_coverage_returns_zero_for_missing_points() -> None:
    assert answer_point_coverage("only retrieval", ["index building", "generation"]) == 0.0
