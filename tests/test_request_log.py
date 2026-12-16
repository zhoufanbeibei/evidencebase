from pathlib import Path

from evidencebase.request_log import RequestLogger


def test_request_logger_records_and_summarizes(tmp_path: Path) -> None:
    logger = RequestLogger(tmp_path / "requests.db")
    logger.record("What is RAG?", "hybrid", "original", 12.5, 3)
    logger.record("What is Graph RAG?", "graph", "original", 20.0, 2)

    summary = logger.summary()

    assert [item["strategy"] for item in summary] == ["graph", "hybrid"]
    assert summary[0]["request_count"] == 1
    assert logger.recent(1)[0]["strategy"] == "graph"
    logger.close()
