from __future__ import annotations

import re

from rank_bm25 import BM25Okapi


_TOKEN_PATTERN = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9_]+")


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in _TOKEN_PATTERN.findall(text)]


class BM25KeywordIndex:
    def __init__(self, chunks: list[dict]) -> None:
        self.chunks = chunks
        self.tokenized_chunks = [tokenize(chunk["text"]) for chunk in chunks]
        self.bm25 = BM25Okapi(self.tokenized_chunks) if chunks else None

    def search(self, query: str, limit: int = 5) -> list[dict]:
        query_tokens = tokenize(query)
        if not query_tokens or self.bm25 is None:
            return []

        scores = self.bm25.get_scores(query_tokens)
        ranked = sorted(
            enumerate(scores),
            key=lambda item: item[1],
            reverse=True,
        )[:limit]
        return [
            {
                "chunk_id": self.chunks[index]["chunk_id"],
                "score": float(score),
                "entity": self.chunks[index],
            }
            for index, score in ranked
        ]
