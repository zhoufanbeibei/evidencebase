from __future__ import annotations

import os

import requests
from dotenv import load_dotenv


class QwenReranker:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.last_tokens: int | None = None

    @classmethod
    def from_env(cls) -> "QwenReranker":
        load_dotenv()
        api_key = os.getenv("DASHSCOPE_API_KEY")
        base_url = os.getenv(
            "QWEN_RERANK_BASE_URL",
            "https://cn-beijing.maas.qianwenaiapi.com/compatible-api/v1",
        )
        model = os.getenv("QWEN_RERANK_MODEL", "qwen3-rerank")
        if not api_key:
            raise ValueError("DASHSCOPE_API_KEY is required")
        return cls(api_key, base_url, model)

    def rerank(self, query: str, results: list[dict], top_n: int) -> list[dict]:
        self.last_tokens = None
        if not results:
            return []

        documents = [result["entity"]["text"] for result in results]
        response = requests.post(
            f"{self.base_url}/reranks",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "query": query,
                "documents": documents,
                "top_n": min(top_n, len(documents)),
                "return_documents": False,
            },
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        self.last_tokens = (payload.get("usage") or {}).get("total_tokens")
        ranked = []
        for rank, item in enumerate(payload.get("results", []), start=1):
            result = dict(results[item["index"]])
            result["rerank_score"] = float(item["relevance_score"])
            result["rerank_rank"] = rank
            ranked.append(result)
        return ranked
