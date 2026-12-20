from __future__ import annotations

import os

from dotenv import load_dotenv
from openai import OpenAI


class QwenEmbeddingProvider:
    def __init__(
        self,
        client: OpenAI,
        model: str,
        dimensions: int = 1024,
        batch_size: int = 10,
    ) -> None:
        self.client = client
        self.model = model
        self.dimensions = dimensions
        self.batch_size = batch_size
        self.total_tokens: int | None = 0

    @classmethod
    def from_env(cls) -> "QwenEmbeddingProvider":
        load_dotenv()
        api_key = os.getenv("DASHSCOPE_API_KEY")
        base_url = os.getenv("QWEN_BASE_URL")
        model = os.getenv("QWEN_EMBEDDING_MODEL")
        if not api_key:
            raise ValueError("DASHSCOPE_API_KEY is required")
        if not base_url:
            raise ValueError("QWEN_BASE_URL is required")
        if not model:
            raise ValueError("QWEN_EMBEDDING_MODEL is required")

        dimensions = int(os.getenv("EMBEDDING_DIM", "1024"))
        client = OpenAI(api_key=api_key, base_url=base_url)
        return cls(client, model, dimensions)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            response = self.client.embeddings.create(
                model=self.model,
                input=batch,
                dimensions=self.dimensions,
                encoding_format="float",
            )
            if not response.usage or response.usage.total_tokens is None:
                self.total_tokens = None
            elif self.total_tokens is not None:
                self.total_tokens += response.usage.total_tokens
            ordered = sorted(response.data, key=lambda item: item.index)
            embeddings.extend(item.embedding for item in ordered)
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
