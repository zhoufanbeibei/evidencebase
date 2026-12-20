from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from time import perf_counter
from datetime import datetime
from datetime import timezone
from pathlib import Path

from evidencebase.graph import build_graph
from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.readers import read_chunks
from evidencebase.ingestion.manifest import load_manifest


STATE_VERSION = 1


def load_index_state(path: Path) -> dict:
    if not path.exists():
        return {
            "state_version": STATE_VERSION,
            "documents": {},
        }
    with path.open("r", encoding="utf-8") as handle:
        state = json.load(handle)
    if state.get("state_version") != STATE_VERSION:
        raise ValueError(f"Unsupported index state version: {state.get('state_version')}")
    if not isinstance(state.get("documents"), dict):
        raise ValueError("Index state documents must be an object")
    return state


def save_index_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    temporary_path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def plan_incremental_sync(
    manifest_path: Path,
    state: dict,
    chunk_size: int,
    chunk_overlap: int,
) -> dict:
    documents = load_manifest(manifest_path)
    current = {}
    for document in documents:
        if document.document_id in current:
            raise ValueError(f"duplicate document_id: {document.document_id}")
        current[document.document_id] = {
            "content_hash": file_sha256(document.local_path),
            "title": document.title,
            "source_url": document.source_url,
        }

    previous_documents = state.get("documents", {})
    parameters_changed = (
        state.get("chunk_size") != chunk_size
        or state.get("chunk_overlap") != chunk_overlap
    )
    added = sorted(set(current) - set(previous_documents))
    removed = sorted(set(previous_documents) - set(current))
    updated = sorted(
        document_id
        for document_id in set(current) & set(previous_documents)
        if parameters_changed
        or any(current[document_id][key] != previous_documents[document_id].get(key, current[document_id][key])
               for key in ("title", "source_url"))
        or current[document_id]["content_hash"]
        != previous_documents[document_id].get("content_hash")
    )
    unchanged = sorted(set(current) & set(previous_documents) - set(updated))
    return {
        "documents": documents,
        "document_map": current,
        "added": added,
        "updated": updated,
        "removed": removed,
        "unchanged": unchanged,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "parameters_changed": parameters_changed,
    }


def sync_index(
    manifest_path: Path,
    chunks_path: Path,
    uri: Path,
    collection_name: str,
    state_path: Path,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
    graph_db: Path | None = None,
    dry_run: bool = False,
) -> dict:
    args = manifest_path, chunks_path, uri, collection_name, state_path, chunk_size, chunk_overlap, graph_db
    if dry_run:
        return _sync(*args, dry_run=True)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock = state_path.with_suffix(state_path.suffix + ".lock.sqlite3")
    with closing(sqlite3.connect(lock, timeout=0)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        return _sync(*args, dry_run=False)


def _sync(manifest_path, chunks_path, uri, collection_name, state_path,
          chunk_size, chunk_overlap, graph_db, dry_run):
    started = perf_counter()
    paths = [manifest_path, chunks_path, uri, state_path]
    if len({path.resolve() for path in paths}) != len(paths):
        raise ValueError("Manifest, chunks, vector store and state need distinct paths")
    state = load_index_state(state_path)
    journal = state_path.with_suffix(state_path.suffix + ".pending")
    pending = json.loads(journal.read_text("utf8")) if journal.exists() else {}
    target = {"collection_name": collection_name, "uri": str(uri.resolve()),
              "chunks_path": str(chunks_path.resolve())}
    for record in (state, pending):
        if any(record.get(key, value) != value for key, value in target.items()):
            raise ValueError("Sync target differs from saved state")
        if record.get("graph_db"):
            saved = Path(record["graph_db"])
            if graph_db and graph_db.resolve() != saved:
                raise ValueError("Use the graph_db registered for this index")
            graph_db = saved
    if graph_db:
        if graph_db.resolve() in {path.resolve() for path in paths}:
            raise ValueError("Graph must have a dedicated database path")
        target["graph_db"] = str(graph_db.resolve())

    plan = plan_incremental_sync(
        manifest_path,
        state,
        chunk_size,
        chunk_overlap,
    )
    outputs = [chunks_path, state_path, journal]
    if graph_db:
        outputs.extend([graph_db, graph_db.with_suffix(".extractions.json"), journal.with_suffix(".staged.jsonl")])
    destinations = {path.resolve() for path in outputs}
    if (len(destinations) != len(outputs) or manifest_path.resolve() in destinations
            or any(doc.local_path.resolve() in destinations for doc in plan["documents"])):
        raise ValueError("Sync outputs must not overwrite source files or one another")
    existing_chunks = _load_chunks_if_present(chunks_path)
    existing_by_document = _group_chunks(existing_chunks)
    dirty = set(pending.get("dirty", []))
    if not uri.exists():
        dirty.update(plan["unchanged"])
    for key in plan["unchanged"]:
        actual = [c["chunk_id"] for c in existing_by_document.get(key, [])]
        if actual != state["documents"][key]["chunk_ids"]:
            dirty.add(key)
    for key in sorted(dirty.intersection(plan["unchanged"])):
        plan["unchanged"].remove(key)
        plan["updated"].append(key)
    changes = {f"{key}_documents": plan[key] for key in ("added", "updated", "removed", "unchanged")}
    if dry_run:
        return {**changes, "pending_recovery": bool(pending), "graph_enabled": bool(graph_db)}
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    documents_by_id = {
        document.document_id: document
        for document in plan["documents"]
    }

    changed_ids = plan["added"] + plan["updated"]
    replacement_chunks = {}
    for document_id in changed_ids:
        document = documents_by_id[document_id]
        replacement_chunks[document_id] = [
            chunk.model_dump()
            for chunk in read_chunks(
                document,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
            )
        ]

    chunks_by_document = {
        document_id: existing_by_document[document_id]
        for document_id in plan["unchanged"]
        if document_id in existing_by_document
    }
    chunks_by_document.update(replacement_chunks)
    all_chunks = [
        chunk
        for document_id in sorted(chunks_by_document)
        for chunk in chunks_by_document[document_id]
    ]

    for key in changed_ids:
        if file_sha256(documents_by_id[key].local_path) != plan["document_map"][key]["content_hash"]:
            raise ValueError(f"Source changed during sync: {key}")
    provider = QwenEmbeddingProvider.from_env()
    index = MilvusVectorIndex(
        uri=uri,
        collection_name=collection_name,
        dimension=provider.dimensions,
    )
    # Include attempted IDs from every interrupted run, even after a manifest reversal.
    old_ids = set(pending.get("attempted", []))
    for key in plan["updated"] + plan["removed"]:
        old_ids.update(state["documents"][key]["chunk_ids"])
    stale_chunk_ids = sorted(old_ids - {chunk["chunk_id"] for chunk in all_chunks})

    chunks_to_upsert = [
        chunk
        for document_id in changed_ids
        for chunk in replacement_chunks[document_id]
    ]
    embeddings = provider.embed_documents([c["text"] for c in chunks_to_upsert]) if chunks_to_upsert else []
    graph_result = None
    graph_refresh = graph_db and (
        not state.get("graph_db") or not graph_db.exists() or pending or changed_ids or plan["removed"]
    )
    if graph_refresh or chunks_to_upsert or stale_chunk_ids or pending:
        save_index_state(journal, {
            **target,
            "dirty": sorted(dirty.union(changed_ids, plan["removed"])),
            "attempted": sorted(old_ids.union(c["chunk_id"] for c in chunks_to_upsert)),
        })
    if graph_refresh:
        changed = set(changed_ids) if state.get("graph_db") and graph_db.exists() and not pending else None
        staged = journal.with_suffix(".staged.jsonl")
        try:
            _write_chunks(staged, all_chunks)
            graph_result = build_graph(staged, graph_db, changed=changed)
        finally:
            staged.unlink(missing_ok=True)
    if chunks_to_upsert:
        index.upsert(chunks_to_upsert, embeddings)
    index.delete_chunk_ids(stale_chunk_ids)

    updated_documents = {}
    for document_id in sorted(chunks_by_document):
        updated_documents[document_id] = {
            **plan["document_map"][document_id],
            "chunk_ids": [
                chunk["chunk_id"] for chunk in chunks_by_document[document_id]
            ],
        }
    new_state = {
        "state_version": STATE_VERSION,
        "index_version": int(state.get("index_version", 0))
        + int(
            bool(
                plan["added"]
                or plan["updated"]
                or plan["removed"]
                or plan["parameters_changed"]
            )
        ),
        "synced_at": datetime.now(timezone.utc).isoformat(),
        **target,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "documents": updated_documents,
    }
    _write_chunks(chunks_path, all_chunks)
    save_index_state(state_path, new_state)
    journal.unlink(missing_ok=True)
    return {
        "recovered": bool(pending),
        "elapsed_ms": round((perf_counter() - started) * 1000, 2),
        "embedding_model": getattr(provider, "model", None),
        "embedding_tokens": getattr(provider, "total_tokens", None),
        "graph": graph_result,
        **changes,
        "upserted_chunks": len(chunks_to_upsert),
        "deleted_chunks": len(stale_chunk_ids),
        "total_chunks": len(all_chunks),
        "index_version": new_state["index_version"],
    }


def _load_chunks_if_present(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _group_chunks(chunks: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk["document_id"], []).append(chunk)
    return grouped


def _write_chunks(path: Path, chunks: list[dict]) -> None:
    temporary_path = path.with_suffix(f"{path.suffix}.tmp")
    with temporary_path.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    temporary_path.replace(path)
