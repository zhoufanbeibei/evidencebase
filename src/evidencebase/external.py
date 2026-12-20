"""Reconcile dedicated external replicas after a successful local sync."""
import argparse
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import requests
from dotenv import load_dotenv

from evidencebase.graph import Neo4jGraphIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.lightrag import LightRAGHttpIndex, managed_documents


def snapshot(db, chunks, allow_empty=False):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        data = {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
                for table in ("chunks", "entities", "mentions", "relations")}
        aliases = {row["entity_id"]: [] for row in data["entities"]}
        for key, alias in conn.execute("SELECT * FROM entity_aliases ORDER BY alias_norm"):
            aliases[key].append(alias)
        for row in data["entities"]:
            row["aliases"] = aliases[row["entity_id"]]
    def order(row):
        return row["chunk_id"]
    rows = sorted(load_chunks(chunks), key=order)
    if len(rows) != len(data["chunks"]):
        raise ValueError("chunk count mismatch")
    for row, stored in zip(rows, sorted(data["chunks"], key=order)):
        row["heading_path"] = " > ".join(row.get("heading_path", []))
        if any(row.get(k) != v for k, v in stored.items()):
            raise ValueError("chunk mismatch")
    if not rows and not allow_empty:
        raise ValueError("empty snapshot requires --allow-empty")
    data["chunks"].sort(key=lambda r: (r["document_id"], r["chunk_index"]))
    return data


def light_api(index, session):
    def call(method, path, **body):
        response = session.request(method, index.base_url + path, json=body or None,
                                   headers={"X-API-Key": index.api_key} if index.api_key else {},
                                   timeout=index.timeout)
        response.raise_for_status()
        return response.json()
    return call


def sync_light(api, chunks, *, check=False):
    if api("GET", "/health")["configuration"]["enable_llm_cache"] is not False:
        raise ValueError("disable LightRAG answer cache before syncing")
    wanted = managed_documents(chunks)

    def inventory():
        docs = {}
        page = 1
        while True:
            result = api("POST", "/documents/paginated", page=page, page_size=200)
            for doc in result["documents"]:
                name = doc["file_path"]
                if not re.fullmatch(r"eb32-[0-9a-f]{64}\.md", name) or name in docs:
                    raise ValueError("unmanaged or duplicate LightRAG source")
                docs[name] = doc
            if not result["pagination"]["has_next"]:
                return docs
            page += 1

    def wait_ready(expected):
        deadline = time.monotonic() + 300
        while True:
            docs = inventory()
            if (expected is None or docs.keys() == expected) and all(
                d["status"] in ("processed", "failed") for d in docs.values()
            ):
                return docs
            if time.monotonic() >= deadline:
                raise TimeoutError("LightRAG pending, rerun after checking pipeline")
            time.sleep(1)

    if check:
        docs = inventory()
        issues = {"missing": sorted(wanted.keys() - docs.keys()),
                  "extra": sorted(docs.keys() - wanted.keys())}
        for name, doc in docs.items():
            if doc["status"] != "processed":
                issues.setdefault(doc["status"], []).append(name)
        return issues

    docs = wait_ready(None)
    obsolete = {k for k, d in docs.items() if k not in wanted or d["status"] == "failed"}
    live = docs.keys() - obsolete
    if obsolete:
        result = api("DELETE", "/documents/delete_document",
                     doc_ids=[docs[k]["id"] for k in obsolete], delete_llm_cache=True)
        if result["status"] != "deletion_started":
            raise RuntimeError(result["status"])
        wait_ready(live)
    for name in sorted(wanted.keys() - live):
        result = api("POST", "/documents/text", text=wanted[name][1], file_source=name)
        if result["status"] != "success":
            raise RuntimeError(result["status"])
        live.add(name)
        if wait_ready(live)[name]["status"] != "processed":
            raise RuntimeError(f"LightRAG failed: {name}, rerun to retry")
    return {"deleted": len(obsolete), "inserted": len(wanted) - len(docs) + len(obsolete)}


def sync_neo(tx, data, *, check=False):
    # Only touch a dedicated database. Plain DELETE also protects unexpected edges.
    if tx.run("MATCH (n) WHERE coalesce(n.eb_owner,'') <> 'eb32' RETURN n LIMIT 1").single():
        raise ValueError("unmanaged Neo4j node")
    counts = {}
    additions = []
    for table, kind, target_label, match in (
        ("mentions", "MENTIONS", "Chunk",
         "MATCH (a:Entity {entity_id:x.entity_id}), (b:Chunk {chunk_id:x.chunk_id})"),
        ("relations", "RELATED_TO", "Entity",
         "MATCH (a:Entity {entity_id:x.source_entity_id}), (b:Entity {entity_id:x.target_entity_id})"),
    ):
        keys = ("entity_id", "chunk_id") if table == "mentions" else (
            "source_entity_id", "target_entity_id")
        pending = {tuple(sorted(x.items())): x for x in data[table]}
        stale = []
        target_key = "chunk_id" if table == "mentions" else "entity_id"
        query = (f"MATCH (a:Entity)-[r:{kind}]->(b:{target_label}) "
                 f"RETURN elementId(r), properties(r), a.entity_id, b.{target_key}")
        for rid, props, source, target in tx.run(query):
            if (props.get(keys[0]) != source or props.get(keys[1]) != target
                    or pending.pop(tuple(sorted(props.items())), None) is None):
                stale.append(rid)
        if stale and not check:
            tx.run("MATCH ()-[r]->() WHERE elementId(r) IN $ids DELETE r", ids=stale).consume()
        counts[table] = len(stale) + len(pending)
        if pending and not check:
            # Apply edges after their endpoints exist.
            additions.append((match, kind, list(pending.values())))

    for table, label, key in (("entities", "Entity", "entity_id"), ("chunks", "Chunk", "chunk_id")):
        wanted = {x[key]: dict(x, eb_owner="eb32") for x in data[table]}
        stale = []
        seen = set()
        for nid, props in tx.run(f"MATCH (n:{label}) RETURN elementId(n), properties(n)"):
            value = props[key]
            if value in seen:
                raise ValueError("duplicate Neo4j node")
            seen.add(value)
            if value not in wanted:
                stale.append(nid)
            elif props == wanted[value]:
                del wanted[value]
        if stale and not check:
            tx.run("MATCH (n) WHERE elementId(n) IN $ids DELETE n", ids=stale).consume()
        if wanted and not check:
            tx.run(f"UNWIND $rows AS x MERGE (n:{label} {{{key}:x.{key}}}) SET n=x",
                   rows=list(wanted.values())).consume()
        counts[table] = len(stale) + len(wanted)

    for match, kind, rows in additions:
        created = tx.run(f"UNWIND $rows AS x {match} CREATE (a)-[r:{kind}]->(b) SET r=x RETURN count(r)",
                         rows=rows).single()[0]
        if created != len(rows):
            raise ValueError("Neo4j edge mismatch")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph-db", type=Path, required=True)
    parser.add_argument("--chunks", type=Path, required=True)
    parser.add_argument("--allow-empty", action="store_true")
    parser.add_argument("--neo4j", action="store_true")
    parser.add_argument("--lightrag", action="store_true")
    args = parser.parse_args()
    if not (args.neo4j or args.lightrag):
        parser.error("select --neo4j and/or --lightrag")
    load_dotenv()
    data = snapshot(args.graph_db, args.chunks, args.allow_empty)
    if args.neo4j:
        with closing(Neo4jGraphIndex.from_env()) as index:
            with index.driver.session(database=index.database) as session:
                print("Neo4j", session.execute_write(sync_neo, data))
    if args.lightrag:
        with requests.Session() as session:
            api = light_api(LightRAGHttpIndex.from_env(), session)
            print("LightRAG", sync_light(api, data["chunks"]))


if __name__ == "__main__":
    main()
