"""Audit a completed local sync and optionally reconcile dedicated replicas."""
import argparse
import json
import sqlite3
from contextlib import ExitStack, closing
from pathlib import Path
from time import perf_counter

import requests
from dotenv import load_dotenv

from evidencebase.embeddings import QwenEmbeddingProvider
from evidencebase.external import light_api, snapshot, sync_light, sync_neo
from evidencebase.graph import Neo4jGraphIndex
from evidencebase.incremental import load_index_state
from evidencebase.indexing.vector_index import MilvusVectorIndex, open_milvus
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.lightrag import LightRAGHttpIndex


def vector_diff(client, collection, rows):
    fields = ["chunk_id", "document_id", "text", "title", "source_url", "chunk_index", "heading_path"]
    stored = client.query(collection_name=collection, filter="", limit=16384, output_fields=fields)
    if len(stored) >= 16384:
        raise ValueError("Milvus audit limit reached, refusing partial comparison")
    actual = {row["chunk_id"]: row for row in stored}
    expected = {row["chunk_id"]: row for row in rows}
    if len(actual) != len(stored):
        raise ValueError("duplicate Milvus chunk")
    return {"missing": sorted(expected.keys() - actual.keys()),
            "extra": sorted(actual.keys() - expected.keys()),
            "changed": sorted(k for k in expected.keys() & actual.keys()
                              if any(actual[k].get(f) != v for f, v in expected[k].items()))}


def audit(state_path, *, repair=False, neo=None, light=None, allow_empty=False):
    started = perf_counter()
    lock = state_path.with_suffix(state_path.suffix + ".lock.sqlite3")
    with closing(sqlite3.connect(lock, timeout=0)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if state_path.with_suffix(state_path.suffix + ".pending").exists():
            raise ValueError("pending sync, recover local index first")
        state = load_index_state(state_path)
        if not state.get("graph_db"):
            raise ValueError("complete local sync with --graph-db first")
        chunks = Path(state["chunks_path"])
        data = snapshot(Path(state["graph_db"]), chunks, allow_empty)
        ids = {}
        for row in data["chunks"]:
            ids.setdefault(row["document_id"], []).append(row["chunk_id"])
        if ids != {k: v["chunk_ids"] for k, v in state["documents"].items()}:
            raise ValueError("state and snapshot mismatch")
        uri, collection = Path(state["uri"]), state["collection_name"]
        if not uri.exists():
            raise ValueError("Milvus database missing, rebuild local index first")

        def inspect():
            with closing(open_milvus(uri)) as client:
                client.load_collection(collection)
                diff = vector_diff(client, collection, data["chunks"])
            issues = {"milvus": diff}
            if neo is not None:
                issues["neo4j"] = neo.execute_read(sync_neo, data, check=True)
            if light is not None:
                issues["lightrag"] = sync_light(light, data["chunks"], check=True)
            return issues

        before = inspect()
        writes = {}
        tokens = 0
        after = before
        if repair and any(any(d.values()) for d in before.values()):
            diff = before["milvus"]
            if any(diff.values()):
                keys = set(diff["missing"] + diff["changed"])
                rows = [r for r in load_chunks(chunks) if r["chunk_id"] in keys] if keys else []
                vectors = []
                if rows:
                    provider = QwenEmbeddingProvider.from_env()
                    vectors = provider.embed_documents([r["text"] for r in rows])
                    tokens = provider.total_tokens
                index = MilvusVectorIndex(uri, collection, len(vectors[0]) if vectors else 0)
                with closing(index.client):
                    writes["milvus"] = {"upsert": index.upsert(rows, vectors),
                                        "delete": index.delete_chunk_ids(diff["extra"])}
            if neo is not None and any(before["neo4j"].values()):
                writes["neo4j"] = neo.execute_write(sync_neo, data)
            if light is not None and any(before["lightrag"].values()):
                writes["lightrag"] = sync_light(light, data["chunks"])
            after = inspect()
        return {"index_version": state["index_version"], "before": before, "writes": writes,
                "after": after, "ok": not any(any(d.values()) for d in after.values()),
                "embedding_tokens": tokens, "elapsed_ms": round((perf_counter() - started) * 1000, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    for flag in ("repair", "neo4j", "lightrag", "allow-empty"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    load_dotenv()
    with ExitStack() as stack:
        neo = light = None
        if args.neo4j:
            index = stack.enter_context(closing(Neo4jGraphIndex.from_env()))
            neo = stack.enter_context(index.driver.session(database=index.database))
        if args.lightrag:
            light = light_api(LightRAGHttpIndex.from_env(), stack.enter_context(requests.Session()))
        report = audit(args.state, repair=args.repair, neo=neo, light=light, allow_empty=args.allow_empty)
        print(json.dumps(report, indent=2))
        if not report["ok"]:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
