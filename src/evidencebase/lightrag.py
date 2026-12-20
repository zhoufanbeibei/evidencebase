from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request
from urllib.request import urlopen

from evidencebase.ingestion.pipeline import load_chunks


def managed_documents(chunks):
    grouped = {}
    for row in sorted(chunks, key=lambda r: r.get("chunk_index", 0)):
        grouped.setdefault(row["document_id"], []).append(row["text"])
    wanted = {}
    for key, parts in grouped.items():
        text = f"EvidenceBase document {key}\n\n" + "\n\n".join(parts)
        digest = hashlib.sha256(text.encode()).hexdigest()
        wanted[f"eb32-{digest}.md"] = (key, text)
    return wanted


class LightRAGHttpIndex:
    """Small adapter for LightRAG Server's /query endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 30,
        chunks_path: Path | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.chunks = load_chunks(chunks_path) if chunks_path else []

    @classmethod
    def from_env(cls, chunks_path: Path | None = None) -> "LightRAGHttpIndex":
        base_url = os.getenv("LIGHTRAG_URL", "http://127.0.0.1:9621")
        timeout = float(os.getenv("LIGHTRAG_TIMEOUT", "30"))
        return cls(base_url, os.getenv("LIGHTRAG_API_KEY"), timeout, chunks_path)

    def search(self, question: str, planner=None, limit: int = 5) -> list[dict]:
        _, hits = self.query(question, limit=limit)
        return hits

    def query(self, question: str, limit: int = 5) -> tuple[str, list[dict]]:
        payload = {
            "query": question,
            "mode": os.getenv("LIGHTRAG_QUERY_MODE", "mix"),
            "include_references": True,
            "include_chunk_content": True,
            "chunk_top_k": limit,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        request = Request(
            f"{self.base_url}/query",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=self.timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        references = body.get("references", [])
        hits = [
            _reference_to_hit(reference, index, self.chunks)
            for index, reference in enumerate(references[:limit])
        ]
        return str(body.get("response") or body.get("answer") or ""), hits

    def close(self) -> None:
        return None


def _reference_to_hit(reference: dict, index: int, chunks: list[dict]) -> dict:
    file_path = str(reference.get("file_path") or reference.get("document_id") or "")
    content = reference.get("content", "")
    if isinstance(content, list):
        content = "\n\n".join(str(item) for item in content)
    document_id = _match_document_id(str(content), file_path, chunks)
    reference_id = str(reference.get("reference_id") or "")
    if file_path.startswith("eb32-"):
        chunks = [row for row in chunks if row["document_id"] == document_id]
    chunk_id = _match_chunk_id(content=str(content), chunks=chunks)
    if not chunk_id:
        chunk_id = reference_id or f"lightrag-{index}"
    return {
        "chunk_id": chunk_id,
        "score": float(reference.get("score", 0.0) or 0.0),
        "entity": {
            "chunk_id": chunk_id,
            "document_id": document_id,
            "title": Path(file_path).name if file_path else "LightRAG reference",
            "source_url": file_path,
            "text": str(content),
            "chunk_index": index,
        },
    }


def _match_document_id(content: str, file_path: str, chunks: list[dict]) -> str:
    if file_path.startswith("eb32-"):
        return managed_documents(chunks).get(file_path, (Path(file_path).stem, ""))[0]
    if file_path:
        path_id = Path(file_path).stem
        for chunk in chunks:
            if chunk["document_id"] == path_id:
                return path_id
    sample = content.strip()[:80]
    if sample:
        for chunk in chunks:
            if sample in chunk["text"]:
                return chunk["document_id"]
    return Path(file_path).stem if file_path else "lightrag"


def _match_chunk_id(content: str, chunks: list[dict]) -> str | None:
    sample = content.strip()[:120]
    if not sample:
        return None
    for chunk in chunks:
        if sample in chunk["text"] or chunk["text"][:120] in content:
            return chunk["chunk_id"]
    return None
