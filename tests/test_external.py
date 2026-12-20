import json

import pytest

from evidencebase.external import snapshot, sync_light
from evidencebase.graph import SQLiteGraphIndex


def test_snapshot_requires_matching_sources(tmp_path):
    db, chunks = tmp_path / "graph.db", tmp_path / "chunks.jsonl"
    graph = SQLiteGraphIndex(db)
    graph.close()
    chunks.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        snapshot(db, chunks)
    assert not snapshot(db, chunks, allow_empty=True)["chunks"]
    chunks.write_text(json.dumps({"chunk_id": "extra"}), encoding="utf-8")
    with pytest.raises(ValueError, match="mismatch"):
        snapshot(db, chunks)


def test_light_reconcile():
    remote = {}
    writes = []

    def api(method, path, **body):
        if path == "/health":
            return {"configuration": {"enable_llm_cache": False}}
        if path == "/documents/paginated":
            return {"documents": list(remote.values()), "pagination": {"has_next": False}}
        writes.append(method)
        if method == "DELETE":
            for key in body["doc_ids"]:
                del remote[key]
            return {"status": "deletion_started"}
        name = body["file_source"]
        remote[name] = {"id": name, "status": "processed", "file_path": name}
        return {"status": "success"}

    rows = [{"document_id": "a", "text": "old"}]
    sync_light(api, rows)
    sync_light(api, rows)
    assert writes == ["POST"]
    next(iter(remote.values()))["status"] = "failed"
    sync_light(api, rows)
    rows[0]["text"] = "new"
    sync_light(api, rows)
    sync_light(api, [])
    assert writes == ["POST", "DELETE", "POST", "DELETE", "POST", "DELETE"]
    remote["foreign"] = {"id": "foreign", "file_path": "notes.md", "status": "processed"}
    with pytest.raises(ValueError, match="unmanaged"):
        sync_light(api, [])
    assert "foreign" in remote
