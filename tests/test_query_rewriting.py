from evidencebase.query_rewriting import QwenQueryRewriter


class FakeChatProvider:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        return self.response


def test_multi_query_keeps_original_and_removes_duplicates() -> None:
    provider = FakeChatProvider("- vector search\n2. vector search\nBM25 retrieval")
    rewriter = QwenQueryRewriter(provider, max_queries=3)

    queries = rewriter.rewrite("How does RAG retrieve evidence?", "multi-query")

    assert queries == [
        "How does RAG retrieve evidence?",
        "vector search",
        "BM25 retrieval",
    ]
    assert provider.calls[0][1] == "How does RAG retrieve evidence?"


def test_step_back_keeps_original_with_general_query() -> None:
    provider = FakeChatProvider("General principles of retrieval augmented generation")
    rewriter = QwenQueryRewriter(provider)

    queries = rewriter.rewrite("How does RRF combine rankings?", "step-back")

    assert queries == [
        "How does RRF combine rankings?",
        "General principles of retrieval augmented generation",
    ]


def test_auto_keeps_single_and_decomposes_compound():
    rewriter = QwenQueryRewriter(None)
    assert rewriter.rewrite("single?", "auto") == ["single?"]
    assert rewriter.rewrite("A？B？", "auto") == ["A？B？", "A", "B"]
