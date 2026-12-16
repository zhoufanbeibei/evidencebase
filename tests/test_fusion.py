from evidencebase.retrieval.fusion import rrf_fuse


def test_rrf_fuse_deduplicates_and_ranks() -> None:
    dense = [
        {"chunk_id": "a", "entity": {"chunk_id": "a"}},
        {"chunk_id": "b", "entity": {"chunk_id": "b"}},
    ]
    sparse = [
        {"chunk_id": "b", "entity": {"chunk_id": "b"}},
        {"chunk_id": "c", "entity": {"chunk_id": "c"}},
    ]

    fused = rrf_fuse([dense, sparse], limit=3, rrf_k=1)

    assert [item["chunk_id"] for item in fused] == ["b", "a", "c"]
