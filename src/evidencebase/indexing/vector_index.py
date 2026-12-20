from __future__ import annotations

from pathlib import Path
import json

from pymilvus import CollectionSchema, DataType, FieldSchema, MilvusClient


def open_milvus(uri: Path):
    # Long external syncs leave Lite idle. Unsolicited pings can trigger GOAWAY.
    return MilvusClient(str(uri), grpc_options={"grpc.keepalive_permit_without_calls": False})


class MilvusVectorIndex:
    def __init__(
        self,
        uri: Path,
        collection_name: str,
        dimension: int,
        recreate: bool = False,
    ) -> None:
        self.client = open_milvus(uri)
        self.collection_name = collection_name
        self.dimension = dimension
        if recreate and self.client.has_collection(self.collection_name):
            self.client.drop_collection(self.collection_name)
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        if self.client.has_collection(self.collection_name):
            self.client.load_collection(self.collection_name)
            return

        fields = [
            FieldSchema(
                name="chunk_id",
                dtype=DataType.VARCHAR,
                is_primary=True,
                max_length=128,
            ),
            FieldSchema(name="document_id", dtype=DataType.VARCHAR, max_length=128),
            FieldSchema(name="title", dtype=DataType.VARCHAR, max_length=512),
            FieldSchema(name="source_url", dtype=DataType.VARCHAR, max_length=2048),
            FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=65535),
            FieldSchema(name="chunk_index", dtype=DataType.INT64),
            FieldSchema(name="heading_path", dtype=DataType.VARCHAR, max_length=2048),
            FieldSchema(
                name="embedding",
                dtype=DataType.FLOAT_VECTOR,
                dim=self.dimension,
            ),
        ]
        schema = CollectionSchema(fields=fields, enable_dynamic_field=False)
        index_params = self.client.prepare_index_params()
        index_params.add_index(
            field_name="embedding",
            index_type="AUTOINDEX",
            metric_type="COSINE",
        )
        self.client.create_collection(
            collection_name=self.collection_name,
            schema=schema,
            index_params=index_params,
        )
        self.client.load_collection(self.collection_name)

    def insert(self, chunks: list[dict], embeddings: list[list[float]]) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")

        rows = self._build_rows(chunks, embeddings)
        if not rows:
            return 0
        self.client.insert(collection_name=self.collection_name, data=rows)
        return len(rows)

    def upsert(self, chunks: list[dict], embeddings: list[list[float]]) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")

        rows = self._build_rows(chunks, embeddings)
        if not rows:
            return 0
        self.client.upsert(collection_name=self.collection_name, data=rows)
        return len(rows)

    def delete_chunk_ids(self, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        result = self.client.delete(
            collection_name=self.collection_name,
            ids=chunk_ids,
        )
        if isinstance(result, dict):
            return int(result.get("delete_count", len(chunk_ids)))
        return len(result) if isinstance(result, list) else len(chunk_ids)

    def _build_rows(
        self,
        chunks: list[dict],
        embeddings: list[list[float]],
    ) -> list[dict]:
        rows = []
        for chunk, embedding in zip(chunks, embeddings, strict=True):
            rows.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "document_id": chunk["document_id"],
                    "title": chunk["title"],
                    "source_url": chunk["source_url"],
                    "text": chunk["text"],
                    "chunk_index": chunk["chunk_index"],
                    "heading_path": " > ".join(chunk.get("heading_path", [])),
                    "embedding": embedding,
                }
            )
        return rows

    def search(self, query_embedding: list[float], limit: int = 5, document_id: str | None = None) -> list[dict]:
        result = self.client.search(
            collection_name=self.collection_name,
            data=[query_embedding],
            filter=f"document_id == {json.dumps(document_id)}" if document_id else "",
            anns_field="embedding",
            limit=limit,
            output_fields=[
                "chunk_id",
                "document_id",
                "title",
                "source_url",
                "text",
                "chunk_index",
                "heading_path",
            ],
        )
        return result[0]
