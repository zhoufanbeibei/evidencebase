from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from openai import APIStatusError, OpenAI


class QwenChatProvider:
    def __init__(self, client: OpenAI, model: str, fallback: str | None = None) -> None:
        self.client = client
        self.model = model
        self.fallback = fallback if fallback != model else None

    @classmethod
    def from_env(cls) -> "QwenChatProvider":
        load_dotenv()
        api_key = os.getenv("DASHSCOPE_API_KEY")
        base_url = os.getenv("QWEN_BASE_URL")
        model = os.getenv("QWEN_CHAT_MODEL")
        if not api_key:
            raise ValueError("DASHSCOPE_API_KEY is required")
        if not base_url:
            raise ValueError("QWEN_BASE_URL is required")
        if not model:
            raise ValueError("QWEN_CHAT_MODEL is required")
        return cls(OpenAI(api_key=api_key, base_url=base_url), model,
                   os.getenv("QWEN_CHAT_FALLBACK_MODEL"))

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        def request(model):
            return self.client.chat.completions.create(
                model=model, temperature=temperature, messages=messages,
            )

        try:
            response = request(self.model)
        except APIStatusError as error:
            code = str(error.code or "").lower()
            unavailable = (
                error.status_code in {404, 429, 500, 502, 503, 504}
                or code in {"modelnotfound", "model.notfound", "freetieronly",
                            "insufficient_quota", "throttling.allocationquota"}
                or "free allocated quota exceeded" in str(error).lower()
            )
            if not self.fallback or not unavailable or code == "arrearage":
                raise
            logging.getLogger(__name__).warning(
                "Chat model %s unavailable (%s), using %s", self.model, error.status_code, self.fallback
            )
            response = request(self.fallback)
        return response.choices[0].message.content or ""

    def answer(self, question: str, context: str) -> str:
        return self.complete(
            system_prompt=(
                "你是 EvidenceBase 的技术资料问答助手。只能依据给定证据回答。"
                "每个重要结论后面引用对应的 chunk_id，格式为 [chunk_id]。"
                "证据不足时直接说明知识库中没有足够证据，不要补充臆测。"
            ),
            user_prompt=f"问题：{question}\n\n证据：\n{context}",
        )
