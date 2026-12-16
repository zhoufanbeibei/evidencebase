from __future__ import annotations

import json
from pathlib import Path

from evidencebase.ingestion.chunking import split_document
from evidencebase.ingestion.manifest import load_manifest


def ingest_manifest(
    manifest_path: Path,
    output_path: Path,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> int:
    chunks_written = 0
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as output:
        for document in load_manifest(manifest_path):
            text = document.local_path.read_text(encoding="utf-8")
            chunks = split_document(document, text, chunk_size, chunk_overlap)
            for chunk in chunks:
                output.write(chunk.model_dump_json() + "\n")
                chunks_written += 1

    return chunks_written


def load_chunks(path: Path) -> list[dict]:
    chunks: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                chunks.append(json.loads(line))
    return chunks
