from __future__ import annotations

import re
from typing import Literal

from evidencebase.generation import QwenChatProvider


RewriteStrategy = Literal["original", "multi-query", "step-back", "auto", "decompose"]


def _clean_query(line: str) -> str:
    return re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line).strip()


def decompose(question: str, max_queries: int = 3) -> list[str]:
    parts = re.split(r"[？；\n]+|[?;](?=\s|$)|，(?:另一方面|同时又要|再(?=给出|依据)|而(?=以|流式))", question)
    parts = _unique_queries([re.sub(r"^(?:另外|此外)[，,]\s*", "", p.strip()) for p in parts])
    return parts if 1 < len(parts) <= max_queries else [question]


class QwenQueryRewriter:
    def __init__(self, chat_provider: QwenChatProvider, max_queries: int = 3) -> None:
        self.chat_provider = chat_provider
        self.max_queries = max_queries

    @classmethod
    def from_env(cls) -> "QwenQueryRewriter":
        return cls(QwenChatProvider.from_env())

    def rewrite(self, question: str, strategy: RewriteStrategy) -> list[str]:
        if strategy == "decompose":
            return decompose(question, self.max_queries)
        if strategy == "auto":
            parts = [part.strip() for part in re.split(r"[?？;；\n]+", question) if part.strip()]
            if len(parts) > 1:
                return _unique_queries([question, *parts])[:self.max_queries]
            return [question]
        if strategy == "original":
            return [question]
        if strategy == "multi-query":
            response = self.chat_provider.complete(
                system_prompt=(
                    "你是检索查询改写器。请根据用户问题生成三个互补的检索问题。"
                    "每行只输出一个问题，不要编号、解释或 Markdown。"
                ),
                user_prompt=question,
            )
            queries = [
                _clean_query(line)
                for line in response.splitlines()
                if _clean_query(line)
            ]
            return _unique_queries([question, *queries])[: self.max_queries]
        if strategy == "step-back":
            response = self.chat_provider.complete(
                system_prompt=(
                    "你是检索查询改写器。请把用户问题改写成一个更一般的背景问题，"
                    "保留回答原问题所需的核心概念。只输出一行问题，不要解释或 Markdown。"
                ),
                user_prompt=question,
            )
            queries = [
                _clean_query(line)
                for line in response.splitlines()
                if _clean_query(line)
            ]
            return _unique_queries([question, *queries])[:2]
        raise ValueError(f"unsupported rewrite strategy: {strategy}")


def _unique_queries(queries: list[str]) -> list[str]:
    seen: set[str] = set()
    unique = []
    for query in queries:
        normalized = query.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)
    return unique
