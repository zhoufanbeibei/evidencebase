import json
from pathlib import Path

from evidencebase.incremental import file_sha256
from evidencebase.incremental import load_index_state
from evidencebase.incremental import plan_incremental_sync
from evidencebase.incremental import save_index_state


def _write_manifest(path: Path, documents: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(document) for document in documents) + "\n",
        encoding="utf-8",
    )


def _document(document_id: str, path: Path) -> dict:
    return {
        "document_id": document_id,
        "title": document_id,
        "source_type": "test",
        "source_url": f"https://example.com/{document_id}",
        "license": "test",
        "version": "1",
        "retrieved_at": "2026-12-14",
        "content_hash": file_sha256(path),
        "language": "en",
        "local_path": str(path),
        "tags": [],
    }


def test_plan_incremental_sync_detects_added_updated_and_removed(tmp_path: Path) -> None:
    document_a = tmp_path / "a.md"
    document_b = tmp_path / "b.md"
    document_a.write_text("new a", encoding="utf-8")
    document_b.write_text("same b", encoding="utf-8")
    manifest = tmp_path / "manifest.jsonl"
    _write_manifest(manifest, [_document("a", document_a), _document("b", document_b)])

    state = {
        "state_version": 1,
        "chunk_size": 800,
        "chunk_overlap": 120,
        "documents": {
            "a": {"content_hash": "old", "chunk_ids": ["a-0000"]},
            "removed": {"content_hash": "gone", "chunk_ids": ["removed-0000"]},
            "b": {"content_hash": file_sha256(document_b), "chunk_ids": ["b-0000"]},
        },
    }

    plan = plan_incremental_sync(manifest, state, chunk_size=800, chunk_overlap=120)

    assert plan["added"] == []
    assert plan["updated"] == ["a"]
    assert plan["removed"] == ["removed"]
    assert plan["unchanged"] == ["b"]


def test_index_state_round_trip(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    state = {"state_version": 1, "documents": {"a": {"chunk_ids": ["a-0000"]}}}

    save_index_state(state_path, state)

    assert load_index_state(state_path) == state
