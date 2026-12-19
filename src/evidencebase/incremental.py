from __future__ import annotations

import hashlib
import json
from datetime import datetime
from datetime import timezone
from pathlib import Path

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
) -> dict:
    state = load_index_state(state_path)
    plan = plan_incremental_sync(
        manifest_path,
        state,
        chunk_size,
        chunk_overlap,
    )
    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    existing_chunks = _load_chunks_if_present(chunks_path)
    existing_by_document = _group_chunks(existing_chunks)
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

    provider = QwenEmbeddingProvider.from_env()
    index = MilvusVectorIndex(
        uri=uri,
        collection_name=collection_name,
        dimension=provider.dimensions,
    )
    old_chunk_ids = [
        chunk_id
        for document_id in plan["updated"] + plan["removed"]
        for chunk_id in state.get("documents", {})
        .get(document_id, {})
        .get("chunk_ids", [])
    ]
    new_chunk_ids = {
        chunk["chunk_id"]
        for document_id in plan["updated"]
        for chunk in replacement_chunks[document_id]
    }
    stale_chunk_ids = [chunk_id for chunk_id in old_chunk_ids if chunk_id not in new_chunk_ids]

    chunks_to_upsert = [
        chunk
        for document_id in changed_ids
        for chunk in replacement_chunks[document_id]
    ]
    if chunks_to_upsert:
        embeddings = provider.embed_documents(
            [chunk["text"] for chunk in chunks_to_upsert]
        )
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
        "collection_name": collection_name,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "documents": updated_documents,
    }
    _write_chunks(chunks_path, all_chunks)
    save_index_state(state_path, new_state)
    return {
        "added_documents": plan["added"],
        "updated_documents": plan["updated"],
        "removed_documents": plan["removed"],
        "unchanged_documents": plan["unchanged"],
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
