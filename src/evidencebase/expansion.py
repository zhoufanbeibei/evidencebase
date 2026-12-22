"""Expand ranked children into same-document evidence without changing retrieval ranks."""
import re

from evidencebase.indexing.keyword_index import tokenize


def expand(hits, corpus, mode):
    if mode not in ("neighbor", "parent"):
        raise ValueError("Unknown expansion mode")
    positions = {(r["document_id"], r["chunk_index"]): r for r in corpus}
    output = list(hits)
    seen = {h["entity"]["chunk_id"] for h in hits}
    for hit in hits:
        child = hit["entity"]
        doc, i = child["document_id"], child["chunk_index"]
        saved = positions.get((doc, i))
        if not saved or saved["chunk_id"] != child["chunk_id"] or saved["text"] != child["text"]:
            raise ValueError("命中块与文本快照不一致，请核对索引与切块文件。")
        start = i // 4 * 4
        indices = (i - 1, i + 1) if mode == "neighbor" else range(start, start + 4)
        for j in indices:
            row = positions.get((doc, j))
            if row and row["chunk_id"] not in seen:
                output.append({"entity": row, "expanded_from": child["chunk_id"]})
                seen.add(row["chunk_id"])
    return output


def balanced_context(question, hits, budget, anchors):
    """Reserve half for ranked children, then pool unused bytes with expanded evidence."""
    terms = set(tokenize(question))
    units = []
    for i, hit in enumerate(hits):
        parts = re.split(r"\n+|(?<=[。！？])|(?<=[.!?])\s+", hit["entity"]["text"])
        for j, part in enumerate(parts):
            text = part.strip()
            if text:
                common = terms.intersection(tokenize(text))
                score = sum(1 if len(t) == 1 else 3 for t in common)
                units.append((-score, i, j, text))
    units.sort()
    selected = {}
    seen = set()
    used = 0
    for first in (True, False):
        for _, i, j, text in units:
            if text in seen or first and i >= anchors:
                continue
            key = hits[i]["entity"]["chunk_id"]
            header = f"chunk_id: {key}\ntext: "
            prefix = "\n" if i in selected else ("\n\n---\n\n" if selected else "") + header
            size = len((prefix + text).encode())
            if used + size <= (budget // 2 if first else budget):
                selected.setdefault(i, []).append((j, text))
                seen.add(text)
                used += size
    if hits and not selected:
        raise ValueError("No evidence fits context_bytes; increase the budget")
    blocks, ids = [], []
    for i in sorted(selected):
        key = hits[i]["entity"]["chunk_id"]
        ids.append(key)
        body = "\n".join(text for _, text in sorted(selected[i]))
        blocks.append(f"chunk_id: {key}\ntext: {body}")
    return "\n\n---\n\n".join(blocks), ids
