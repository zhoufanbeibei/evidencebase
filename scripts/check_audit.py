"""Exercise audit/repair on disposable, empty Phase 32 test services only."""
import json
import sys
from pathlib import Path
from tempfile import mkdtemp

import requests
from neo4j import GraphDatabase

from evidencebase.audit import audit
from evidencebase.external import light_api
from evidencebase.incremental import file_sha256, sync_index
from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.lightrag import LightRAGHttpIndex


def check(root, neo, light):
    if neo.run("MATCH (n) RETURN n LIMIT 1").single() or light(
        "POST", "/documents/paginated", page=1
    )["pagination"]["total_count"]:
        raise RuntimeError("test services must be empty")
    manifest, chunks, uri, state, graph = [
        root / name for name in ("sources.jsonl", "chunks.jsonl", "vectors.db", "state.json", "graph.db")
    ]
    results = {}

    def publish(name, docs):
        with manifest.open("w", encoding="utf8") as stream:
            for key, text in docs.items():
                path = root / f"{key}.md"
                path.write_text(text, encoding="utf8")
                row = dict(document_id=key, title=key, source_type="test", source_url=f"https://example.org/{key}",
                           version="1", license="test", retrieved_at="2026-12-20", language="en",
                           content_hash=file_sha256(path), local_path=str(path))
                stream.write(json.dumps(row) + "\n")
        result = sync_index(manifest, chunks, uri, "audit_test", state, graph_db=graph)
        results[name] = {k: result[k] for k in ("upserted_chunks", "deleted_chunks", "embedding_tokens", "elapsed_ms")}
        results[name]["extraction_usage"] = result["graph"]["extraction_usage"]
        results[name]["embedding_model"] = result["embedding_model"]
        print(name, results[name], flush=True)

    def run(name, repair=False):
        report = audit(state, neo=neo, light=light, repair=repair, allow_empty=True)
        report["lightrag_tokens"] = None if "lightrag" in report["writes"] else 0
        results[name] = report
        print(name, report["ok"], report["writes"], flush=True)
        assert report["ok"] == repair
        return report

    docs = {"a": "LegacyAlpha uses Redis.", "b": "Beta uses SQLite.", "c": "Gamma uses FastAPI."}
    publish("initial", docs)
    run("seed", True)
    del docs["a"]
    docs.update(b="Beta now uses PostgreSQL.", d="Delta uses Milvus.")
    publish("change", docs)
    rows = {r["document_id"]: r for r in load_chunks(chunks)}
    index = MilvusVectorIndex(uri, "audit_test", 1024)
    index.delete_chunk_ids([rows["d"]["chunk_id"]])
    index.upsert([dict(rows["b"], text="old"), dict(rows["c"], chunk_id="orphan")],
                 [[0.1] * 1024] * 2)
    index.client.close()
    neo.run("MATCH (c:Chunk {document_id:'c'}) SET c.text='wrong'").consume()
    first = run("detect")
    assert all(first["before"]["milvus"].values())
    assert first["before"]["neo4j"]["chunks"] == 4
    assert len(first["before"]["lightrag"]["extra"]) == len(first["before"]["lightrag"]["missing"]) == 2
    fixed = run("repair", True)
    assert first["before"] == fixed["before"]
    assert fixed["writes"]["milvus"] == {"upsert": 2, "delete": 1}
    assert fixed["writes"]["lightrag"] == {"deleted": 2, "inserted": 2}
    clean = run("repeat", True)
    assert not clean["writes"]
    publish("remove_all", {})
    run("cleanup", True)
    return results


if __name__ == "__main__":
    root = Path(mkdtemp(dir=Path("data/index").resolve()))
    print(root, flush=True)
    with GraphDatabase.driver("bolt://127.0.0.1:17688", auth=None) as driver, requests.Session() as client:
        client.trust_env = False
        with driver.session() as session:
            results = check(root, session, light_api(LightRAGHttpIndex("http://127.0.0.1:19621"), client))
    Path(sys.argv[1]).write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
