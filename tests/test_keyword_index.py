from evidencebase.indexing.keyword_index import BM25KeywordIndex


def test_bm25_returns_matching_chunk() -> None:
    index = BM25KeywordIndex(
        [
            {"chunk_id": "a", "text": "Milvus collection index search"},
            {"chunk_id": "b", "text": "Graph RAG entity relationship"},
        ]
    )

    hits = index.search("Milvus collection", limit=1)

    assert hits[0]["chunk_id"] == "a"
