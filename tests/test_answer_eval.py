from evidencebase.evaluation.answer_eval import answer_point_coverage
from evidencebase.evaluation.answer_eval import extract_citation_ids
from evidencebase.evaluation.answer_eval import summarize_answer_reports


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


def test_summarize_answer_reports_uses_common_question_count(tmp_path) -> None:
    import json

    payload = {
        "question_count": 2,
        "backends": {
            "sqlite": {
                "metrics": {
                    "answer_point_coverage_mean": 0.5,
                    "citation_precision_mean": 0.5,
                    "citation_source_recall_mean": 0.5,
                },
                "latency_ms": {"answer_mean": 10, "answer_p95": 20},
            }
        },
    }
    path = tmp_path / "sqlite.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = summarize_answer_reports({"sqlite": path})
    assert report["best_answer_coverage_backend"] == "sqlite"
    assert report["backends"]["sqlite"]["coverage_gap_to_best"] == 0.0
