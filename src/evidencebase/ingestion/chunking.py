from __future__ import annotations

import re

from langchain_text_splitters import RecursiveCharacterTextSplitter

from evidencebase.schemas import ChunkRecord, DocumentRecord


_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def _heading_path(text: str) -> list[str]:
    headings: dict[int, str] = {}
    for line in text.splitlines():
        match = _HEADING_PATTERN.match(line)
        if not match:
            continue
        level = len(match.group(1))
        headings[level] = match.group(2).strip()
        headings = {key: value for key, value in headings.items() if key <= level}
    return [headings[level] for level in sorted(headings)]


def split_document(
    document: DocumentRecord,
    text: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[ChunkRecord]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be between 0 and chunk_size")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", "。", "！", "？", ". ", " ", ""],
    )
    texts = splitter.split_text(text)
    return [
        ChunkRecord(
            chunk_id=f"{document.document_id}-{index:04d}",
            document_id=document.document_id,
            text=chunk,
            chunk_index=index,
            source_url=document.source_url,
            title=document.title,
            heading_path=_heading_path(chunk),
        )
        for index, chunk in enumerate(texts)
    ]
