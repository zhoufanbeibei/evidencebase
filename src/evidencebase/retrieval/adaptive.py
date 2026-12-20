"""Rule-based routing and coverage for independent subquestions."""
import re

from evidencebase.query_rewriting import decompose


def plan(question, document_id=None):
    parts = decompose(question)
    if len(parts) > 1 and re.search(r"[；;]", question) and not re.search(
        r"哪|什么|如何|怎么|是否|怎样|多少|为何|为什么|\b(?:what|how|why)\b", parts[0], re.I
    ):
        parts = [question]
    if document_id:
        return "hybrid", parts
    return ("rerank" if len(parts) > 1 else "dense"), parts
