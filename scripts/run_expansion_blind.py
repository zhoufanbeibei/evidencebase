"""Run the sealed, single-source cohort on a dedicated engineering index."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from check_release import sources
from evaluate_adaptive import rank_branches
from evaluate_expansion import BUDGET, compare
from evidencebase.context import compact_context, extract_citation_ids
from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.expansion import balanced_context, expand
from evidencebase.generation import QwenChatProvider
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.retrieval.adaptive import plan
from evidencebase.retrieval.hybrid import HybridRetriever
from evidencebase.retrieval.reranker import QwenReranker


def run(uri, folder):
    path = Path("data/eval/phase35_blind.jsonl")
    policy = json.loads(Path("experiments/release/phase35_freeze.json").read_text("utf8"))
    if not uri.exists() or sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != policy["blind_sha256"]:
        raise ValueError("Missing index or unexpected blind set")
    for name in ("engineering_dev_v3", "engineering_test", "questions"):
        if sources(path) & sources(f"data/eval/{name}.jsonl"):
            raise ValueError("Source leakage")
    folder.mkdir(exist_ok=False)
    rows = load_chunks(path)
    corpus = load_chunks(Path("data/chunks/engineering.jsonl"))
    chunks = {r["chunk_id"]: r for r in corpus}
    provider = QwenEmbeddingProvider.from_env()
    index = MilvusVectorIndex(uri, "evidencebase_chunks", provider.dimensions)
    retriever = HybridRetriever(provider, index, BM25KeywordIndex(corpus))
    reranker = QwenReranker.from_env()
    ranks = {}
    for q in rows:
        question = q["question"]
        route, queries = plan(question)
        vectors = provider.embed_documents(queries)
        if route == "dense":
            hits = index.search(vectors[0], limit=5)
        else:
            hits, _ = rank_branches(question, list(zip(queries, vectors)), retriever, reranker, 10, 60)
        ranks[q["id"]] = [h["entity"]["chunk_id"] for h in hits[:5]]
    report = dict(ranks=ranks, results=compare(rows, ranks))
    (folder / "blind.json").write_text(json.dumps(report, ensure_ascii=False), "utf8")

    def generate(q):
        children = [{"entity": chunks[k]} for k in ranks[q["id"]]]
        question = q["question"]
        chat = QwenChatProvider.from_env()
        for mode in ("original", "parent_balanced"):
            output = folder / f"{q['id']}_{mode}.json"
            if mode == "original":
                text, ids = compact_context(children, BUDGET)
            else:
                text, ids = balanced_context(question, expand(children, corpus, "parent"), BUDGET, len(children))
            answer = chat.answer(question, text)
            result = dict(id=q["id"], mode=mode, answer=answer, usage=chat.last_usage,
                          match=q["answer_points"][0].casefold() in answer.casefold(),
                          outside=sorted(set(extract_citation_ids(answer)) - set(ids)))
            output.write_text(json.dumps(result, ensure_ascii=False), "utf8")

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(generate, rows))
    report["answers"] = [json.loads(p.read_text("utf8")) for p in sorted(folder.glob("blind*_*.json"))]
    (folder / "paired.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))