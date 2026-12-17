from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.request import Request
from urllib.request import urlopen


class LightRAGHttpIndex:
    """Small adapter for LightRAG Server's /query endpoint."""

    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 30):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "LightRAGHttpIndex":
        base_url = os.getenv("LIGHTRAG_URL", "http://127.0.0.1:9621")
        timeout = float(os.getenv("LIGHTRAG_TIMEOUT", "30"))
        return cls(base_url, os.getenv("LIGHTRAG_API_KEY"), timeout)

    def search(self, question: str, planner=None, limit: int = 5) -> list[dict]:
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
        return [_reference_to_hit(reference, index) for index, reference in enumerate(references[:limit])]

    def close(self) -> None:
        return None


def _reference_to_hit(reference: dict, index: int) -> dict:
    file_path = str(reference.get("file_path") or reference.get("document_id") or "")
    document_id = Path(file_path).stem if file_path else "lightrag"
    content = reference.get("content", "")
    if isinstance(content, list):
        content = "\n\n".join(str(item) for item in content)
    chunk_id = str(reference.get("reference_id") or f"lightrag-{index}")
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
