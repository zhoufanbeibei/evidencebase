import json
import sqlite3

import pytest

from evidencebase import graph, incremental
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from test_incremental import _document, _write_manifest


@pytest.fixture
def store(tmp_path, monkeypatch):
    rows = {}

    class Provider:
        dimensions = 1
        total_tokens = 0

        def embed_documents(self, texts):
            return [[1] for _ in texts]

    class Index:
        def __init__(self, **kwargs):
            kwargs['uri'].touch()

        def upsert(self, chunks, vectors):
            rows.update({c["chunk_id"]: c["text"] for c in chunks})

        def delete_chunk_ids(self, ids):
            for key in ids:
                rows.pop(key, None)

    monkeypatch.setattr(incremental, "MilvusVectorIndex", Index)
    monkeypatch.setattr(incremental.QwenEmbeddingProvider, "from_env", Provider)
    return (tmp_path / "manifest", tmp_path / "chunks", tmp_path / "db", "test", tmp_path / "state"), rows


def test_recover_after_upsert_even_if_manifest_reverts(store, tmp_path, monkeypatch):
    args, rows = store
    path = tmp_path / "note.md"
    path.write_text("original")
    _write_manifest(args[0], [_document("a", path)])
    incremental.sync_index(*args)
    path.write_text("interrupted " * 200)
    _write_manifest(args[0], [_document("a", path), _document("b", path)])
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("disk full")
        patch.setattr(incremental, "_write_chunks", fail)
        with pytest.raises(RuntimeError):
            incremental.sync_index(*args)
    assert "b-0000" in rows
    path.write_text("original")
    _write_manifest(args[0], [_document("a", path)])
    result = incremental.sync_index(*args)
    assert rows == {"a-0000": "original"}
    assert result["recovered"] and not incremental.sync_index(*args)["recovered"]


def test_graph_failure_then_retry_and_delete_last(store, tmp_path, monkeypatch):
    args, rows = store
    path = tmp_path / "doc.md"
    path.write_text("original")
    db = tmp_path / "graph.db"
    _write_manifest(args[0], [_document("a", path)])

    class Extractor:
        def extract(self, text):
            return {"entities": [{"name": text, "type": "name"}], "relations": []}

    monkeypatch.setattr(graph.QwenGraphExtractor, "from_env", Extractor)
    incremental.sync_index(*args, graph_db=db)
    path.write_text("changed")
    with monkeypatch.context() as patch:
        def fail(self, text):
            raise RuntimeError("offline")
        patch.setattr(Extractor, "extract", fail)
        with pytest.raises(RuntimeError):
            incremental.sync_index(*args)
    assert rows["a-0000"] == "original"
    incremental.sync_index(*args)
    assert rows["a-0000"] == "changed"
    _write_manifest(args[0], [])
    incremental.sync_index(*args)
    assert not rows and not args[1].read_text()
    assert BM25KeywordIndex([]).search("changed") == []
    with sqlite3.connect(db) as conn:
        for table in ("chunks", "entities", "mentions", "relations", "entity_aliases"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert json.loads(db.with_suffix(".extractions.json").read_text()) == {}


def test_missing_chunks_repaired_and_duplicate_ids_rejected(store, tmp_path):
    args, rows = store
    path = tmp_path / "a.md"
    path.write_text("hello")
    doc = _document("a", path)
    _write_manifest(args[0], [doc])
    incremental.sync_index(*args)
    args[1].write_text("")
    incremental.sync_index(*args)
    assert json.loads(args[1].read_text())["text"] == "hello"
    _write_manifest(args[0], [doc, doc])
    with pytest.raises(ValueError, match="duplicate"):
        incremental.sync_index(*args)


def test_preview_and_exclusive_writer(store, tmp_path):
    args, rows = store
    doc = tmp_path / "doc.md"
    doc.write_text("alpha")
    _write_manifest(args[0], [_document("a", doc)])
    before = set(tmp_path.iterdir())
    assert incremental.sync_index(*args, dry_run=True)["added_documents"] == ["a"]
    assert set(tmp_path.iterdir()) == before
    lock = sqlite3.connect(args[-1].with_suffix(".lock.sqlite3"))
    try:
        lock.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            incremental.sync_index(*args)
    finally:
        lock.close()
    assert not rows
    incremental.sync_index(*args)
    assert incremental.sync_index(*args)["upserted_chunks"] == 0
    args[2].unlink()
    assert incremental.sync_index(*args)["upserted_chunks"] == 1


def test_graph_batch_rolls_back_on_second_document(tmp_path, monkeypatch):
    db = tmp_path / "graph.db"
    chunks = tmp_path / "chunks"
    class Extractor:
        def extract(self, text):
            return {"entities": [], "relations": []}
    monkeypatch.setattr(graph.QwenGraphExtractor, "from_env", Extractor)
    rows = [dict(document_id=key, chunk_id=key+"-0", title=key,
                 source_url="url", text="old", chunk_index=0) for key in ("a", "b")]
    chunks.write_text("\n".join(map(json.dumps, rows)))
    graph.build_graph(chunks, db)
    rows[0]["text"] = "new"
    rows[1]["chunk_id"] = "a-0"
    chunks.write_text("\n".join(map(json.dumps, rows)))
    with pytest.raises(sqlite3.IntegrityError):
        graph.build_graph(chunks, db)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT text FROM chunks").fetchall() == [("old",), ("old",)]


def test_sync_cannot_overwrite_original_or_switch_target(store, tmp_path):
    args, rows = store
    path = tmp_path / "a.md"
    path.write_text("safe")
    _write_manifest(args[0], [_document("a", path)])
    with pytest.raises(ValueError, match="overwrite"):
        incremental.sync_index(args[0], path, *args[2:])
    assert path.read_text() == "safe"
    incremental.sync_index(*args)
    with pytest.raises(ValueError, match="target"):
        incremental.sync_index(args[0], args[1], tmp_path / "other", *args[3:])
