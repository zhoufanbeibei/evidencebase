from pathlib import Path

from evidencebase.indexing.vector_index import MilvusVectorIndex


def test_milvus_lite_insert_and_search(tmp_path: Path) -> None:
    index = MilvusVectorIndex(
        uri=tmp_path / "test_milvus.db",
        collection_name="chunks",
        dimension=3,
    )
    chunks = [
        {
            "chunk_id": "doc-0000",
            "document_id": "doc",
            "title": "Test",
            "source_url": "https://example.com",
            "text": "vector test",
            "chunk_index": 0,
            "heading_path": ["Test"],
        }
    ]

    assert index.insert(chunks, [[1.0, 0.0, 0.0]]) == 1
    hits = index.search([1.0, 0.0, 0.0], limit=1)

    assert hits[0]["entity"]["chunk_id"] == "doc-0000"

    updated_chunk = {**chunks[0], "text": "updated vector test"}
    assert index.upsert([updated_chunk], [[1.0, 0.0, 0.0]]) == 1
    updated_hits = index.search([1.0, 0.0, 0.0], limit=1)
    assert updated_hits[0]["entity"]["text"] == "updated vector test"

    assert index.delete_chunk_ids(["doc-0000"]) == 1
