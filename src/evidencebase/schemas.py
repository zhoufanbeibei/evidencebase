from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    document_id: str
    title: str
    source_type: str
    source_url: str
    license: str
    version: str
    retrieved_at: str
    content_hash: str
    language: str
    local_path: Path
    tags: list[str] = Field(default_factory=list)


class ChunkRecord(BaseModel):
    chunk_id: str
    document_id: str
    text: str
    chunk_index: int
    source_url: str
    title: str
    heading_path: list[str] = Field(default_factory=list)

