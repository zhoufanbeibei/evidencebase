from pathlib import Path

import pytest

from evidencebase.ingestion.chunking import split_document
from evidencebase.schemas import DocumentRecord


def make_document() -> DocumentRecord:
    return DocumentRecord(
        document_id="doc-001",
        title="Test document",
        source_type="test",
        source_url="https://example.com/doc",
        license="test",
        version="1",
        retrieved_at="2026-12-11",
        content_hash="hash",
        language="en",
        local_path=Path("test.md"),
    )


def test_split_document_keeps_metadata() -> None:
    chunks = split_document(make_document(), "# Heading\n\n" + "word " * 300)

    assert len(chunks) > 1
    assert chunks[0].document_id == "doc-001"
    assert chunks[0].chunk_id == "doc-001-0000"
    assert chunks[0].source_url == "https://example.com/doc"


def test_invalid_overlap_is_rejected() -> None:
    with pytest.raises(ValueError):
        split_document(make_document(), "text", chunk_size=100, chunk_overlap=100)
