"""Exercise real local backends in an isolated directory, including a failed write."""
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import mkdtemp
from unittest.mock import patch

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.incremental import file_sha256, sync_index
from evidencebase.indexing.keyword_index import BM25KeywordIndex
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks


def check(root):
    manifest, chunks, uri, state, graph = [
        root / name for name in ("sources.jsonl", "chunks.jsonl", "vectors.db", "state.json", "graph.db")
    ]
    args = (manifest, chunks, uri, "lifecycle", state)
    results = {}
    provider = QwenEmbeddingProvider.from_env()
    query = provider.embed_query("LegacyAlpha Beta TransientDelta")
    docs = {"a": "LegacyAlpha stores vectors in Milvus. " * 32, "b": "Beta uses SQLite for metadata."}

    def publish():
        with manifest.open("w", encoding="utf8") as stream:
            for key, text in docs.items():
                path = root / f"{key}.md"
                path.write_text(text, encoding="utf8")
                row = dict(document_id=key, title=key, source_type="test", source_url=f"https://example.org/{key}",
                           version="1", license="test", retrieved_at="2026-12-20", language="en",
                           content_hash=file_sha256(path), local_path=str(path))
                stream.write(json.dumps(row) + "\n")

    def run(name):
        publish()
        result = sync_index(*args, graph_db=graph if not results else None)
        rows = load_chunks(chunks)
        expected = {c["chunk_id"]: c["text"] for c in rows}
        assert {c["document_id"] for c in rows} == set(docs)
        assert all(c["text"] in docs[c["document_id"]] for c in rows)
        with sqlite3.connect(graph) as db:
            assert dict(db.execute("SELECT chunk_id, text FROM chunks")) == expected
            for table in ("mentions", "relations"):
                assert not db.execute(f"SELECT chunk_id FROM {table} EXCEPT SELECT chunk_id FROM chunks").fetchall()
        assert set(json.loads(graph.with_suffix(".extractions.json").read_text("utf8"))) == set(docs)
        index = MilvusVectorIndex(uri, "lifecycle", provider.dimensions)
        stored = index.client.query(collection_name="lifecycle", filter="", limit=100, output_fields=["chunk_id", "text"])
        assert {r["chunk_id"]: r["text"] for r in stored} == expected
        nearest = index.search(query, limit=10)
        assert all(expected[h["entity"]["chunk_id"]] == h["entity"]["text"] for h in nearest)
        assert bool(nearest) == bool(expected)
        hits = BM25KeywordIndex(rows).search("LegacyAlpha Beta", limit=100)
        assert {r["chunk_id"]: r["entity"]["text"] for r in hits} == expected
        results[name] = result
        print(name, result["total_chunks"], result["embedding_tokens"], result["elapsed_ms"], flush=True)

    run("initial")
    run("unchanged")
    docs["c"] = "Gamma uses FastAPI for routing."
    run("add")
    docs["a"] = "CurrentAlpha uses BM25."
    run("shrink")
    del docs["b"]
    run("delete")
    docs["temp"] = "TransientDelta uses Redis."
    publish()
    with patch.object(MilvusVectorIndex, "delete_chunk_ids", side_effect=RuntimeError("injected")):
        try:
            sync_index(*args)
        except RuntimeError as exc:
            assert str(exc) == "injected"
        else:
            raise AssertionError("Failure injection did not run")
    del docs["temp"]
    run("recover_reverted_manifest")
    assert results["recover_reverted_manifest"]["recovered"]
    docs.clear()
    run("empty")
    return results


if __name__ == "__main__":
    parent = Path("data/index")
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix="lifecycle-", dir=parent))
    print(root, flush=True)
    results = check(root)
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2), "utf8")
