"""Extract ranked evidence without changing the source records."""
import re

from markdown_it import MarkdownIt


_CITATION_PATTERN = re.compile(r"\[(?:chunk_id:\s*)?([A-Za-z0-9][A-Za-z0-9_-]*)\](?!\()")


def extract_citation_ids(answer: str) -> list[str]:
    ids = {}
    for block in MarkdownIt().parse(answer):
        if block.type != "inline":
            continue
        in_link = False
        for token in block.children:
            if token.type in ("link_open", "link_close"):
                in_link = token.type == "link_open"
            elif token.type == "text" and not in_link:
                for key in _CITATION_PATTERN.findall(token.content):
                    ids[key] = None
    return list(ids)


def _trim_overlap(text, previous):
    for other in previous:
        for size in range(min(len(text), len(other), 256), 31, -1):
            if other.endswith(text[:size]):
                text = text[size:]
                break
            if other.startswith(text[-size:]):
                text = text[:-size]
                break
    return text.strip()


def compact_context(hits, budget):
    """Budget includes chunk IDs and separators, measured in UTF-8 bytes."""
    if budget <= 0:
        raise ValueError("context_bytes must be positive")
    context = ""
    ids = []
    seen = set()
    passages = {}
    for hit in hits:
        row = hit["entity"]
        original = row["text"].strip()
        if not original or original in seen:
            continue
        previous = passages.setdefault(row["document_id"], [])
        text = _trim_overlap(original, previous)
        header = ("\n\n---\n\n" if context else "") + f"chunk_id: {row['chunk_id']}\ntext: "
        remaining = budget - len((context + header).encode())
        if len(text.encode()) > remaining:
            units = re.split(r"\n+|(?<=[。！？])|(?<=[.!?])\s+", text)
            kept = []
            for unit in units:
                if not unit.strip():
                    continue
                size = len(unit.encode()) + (1 if kept else 0)
                if size <= remaining:
                    kept.append(unit)
                    remaining -= size
            text = "\n".join(kept)
        if text:
            context += header + text
            ids.append(row["chunk_id"])
            previous.append(text)
            seen.add(original)
    if hits and not ids:
        raise ValueError("No evidence fits context_bytes; increase the budget")
    return context, ids
