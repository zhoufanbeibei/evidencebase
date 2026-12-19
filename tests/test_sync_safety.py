import json

import pytest

from evidencebase import incremental, graph
from evidencebase.ingestion.pipeline import ingest_manifest
from test_incremental import _document, _write_manifest


def test_sync_failure_preserves_old_vectors_and_state(tmp_path, monkeypatch):
    path = tmp_path / "doc.md"
    path.write_text("old evidence " * 200)
    manifest = tmp_path / "sources.jsonl"
    _write_manifest(manifest, [_document("doc", path)])
    args = manifest, tmp_path / "chunks", tmp_path / "db", "test", tmp_path / "state"

    class Provider:
        dimensions = 1

        def embed_documents(self, texts):
            return [[1] for _ in texts]

    deleted = []
    class Index:
        def __init__(self, **kwargs):
            pass

        def upsert(self, chunks, vectors):
            pass

        def delete_chunk_ids(self, ids):
            deleted.extend(ids)

    monkeypatch.setattr(incremental, "MilvusVectorIndex", Index)
    monkeypatch.setattr(incremental.QwenEmbeddingProvider, "from_env", Provider)
    incremental.sync_index(*args)
    old = args[-1].read_bytes()
    path.write_text("short")

    def fail(*args):
        raise RuntimeError("offline")

    monkeypatch.setattr(Provider, "embed_documents", fail)
    with pytest.raises(RuntimeError, match="offline"):
        incremental.sync_index(*args)
    assert not deleted and args[-1].read_bytes() == old


def test_graph_refresh_prunes_deleted_documents(tmp_path, monkeypatch):
    class Extractor:
        def extract(self, text):
            return {"entities": [{"name": "RAG", "type": "topic"}], "relations": []}

    monkeypatch.setattr(graph.QwenGraphExtractor, "from_env", Extractor)
    chunks, db = tmp_path / "chunks", tmp_path / "db"
    chunks.write_text(json.dumps(dict(document_id="d", chunk_id="d-1", title="RAG",
                                      source_url="url", text="RAG", chunk_index=0)))
    assert graph.build_graph(chunks, db)["chunks"] == 1
    chunks.write_text("")
    assert graph.build_graph(chunks, db)["chunks"] == 0
    assert json.loads(db.with_suffix(".extractions.json").read_text()) == {}


def test_failed_ingest_keeps_previous_chunks(tmp_path):
    manifest, chunks = tmp_path / "manifest", tmp_path / "chunks"
    chunks.write_text("previous")
    manifest.write_text("invalid")
    with pytest.raises(ValueError):
        ingest_manifest(manifest, chunks)
    assert chunks.read_text() == "previous"
