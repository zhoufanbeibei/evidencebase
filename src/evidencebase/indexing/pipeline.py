from __future__ import annotations

from pathlib import Path

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.indexing.vector_index import MilvusVectorIndex


def build_vector_index(
    chunks_path: Path,
    uri: Path,
    collection_name: str,
    recreate: bool = False,
) -> int:
    chunks = load_chunks(chunks_path)
    provider = QwenEmbeddingProvider.from_env()
    embeddings = provider.embed_documents([chunk["text"] for chunk in chunks])
    index = MilvusVectorIndex(
        uri=uri,
        collection_name=collection_name,
        dimension=provider.dimensions,
        recreate=recreate,
    )
    return index.insert(chunks, embeddings)
