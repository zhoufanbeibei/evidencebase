from __future__ import annotations

import json
from pathlib import Path

from evidencebase.ingestion.readers import read_chunks
from evidencebase.ingestion.manifest import load_manifest


def ingest_manifest(
    manifest_path: Path,
    output_path: Path,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> int:
    chunks_written = 0
    output_path.parent.mkdir(parents=True, exist_ok=True)

    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8") as output:
            for document in load_manifest(manifest_path):
                chunks = read_chunks(document, chunk_size, chunk_overlap)
                for chunk in chunks:
                    output.write(chunk.model_dump_json() + "\n")
                    chunks_written += 1

        temporary.replace(output_path)
    finally:
        temporary.unlink(missing_ok=True)
    return chunks_written


def load_chunks(path: Path) -> list[dict]:
    chunks: list[dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                chunks.append(json.loads(line))
    return chunks
