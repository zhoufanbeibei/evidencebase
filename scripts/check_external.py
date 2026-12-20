"""Run only against empty disposable services on loopback. Uses real model calls."""
import requests
from evidencebase.external import light_api, sync_light
from evidencebase.lightrag import LightRAGHttpIndex, _reference_to_hit
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from neo4j import GraphDatabase

from evidencebase.external import snapshot, sync_neo
from evidencebase.graph import SQLiteGraphIndex


def run(session, root):
    db = root / "test.db"
    chunks = root / "chunks.jsonl"
    graph = SQLiteGraphIndex(db)

    def version(name):
        rows = [dict(chunk_id="a-0000", document_id="a", text=f"{name} uses Redis.",
                     title="a", source_url="https://example.org/a", chunk_index=0)] if name else []
        chunks.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        graph.replace_document("a", rows, {
            "entities": [dict(name=x, type="topic") for x in [name, "Redis"]],
            "relations": [dict(source=name, target="Redis", type="USES")]
        } if name else {})
        return snapshot(db, chunks, allow_empty=True)

    def current():
        return session.run("MATCH (n:Chunk) RETURN n.text").value()

    def interrupt(tx, data):
        sync_neo(tx, data)
        raise ConnectionError("injected")

    old = version("LegacyAlpha")
    print(session.execute_write(sync_neo, old))
    assert current() == ["LegacyAlpha uses Redis."]
    unchanged = session.execute_write(sync_neo, old)
    assert not any(unchanged.values())
    new = version("CurrentBeta")
    try:
        session.execute_write(interrupt, new)
    except ConnectionError:
        assert current() == ["LegacyAlpha uses Redis."]
    else:
        raise AssertionError("Neo4j interruption missing")
    print(session.execute_write(sync_neo, new))
    assert current() == ["CurrentBeta uses Redis."]
    unchanged = session.execute_write(sync_neo, new)
    assert not any(unchanged.values())
    print(session.execute_write(sync_neo, version(None)))
    assert session.run("MATCH (n) RETURN count(n)").single()[0] == 0
    graph.close()



def check_light(api):
    if api("POST", "/documents/paginated", page=1)["pagination"]["total_count"]:
        raise RuntimeError("LightRAG test workspace must be empty")
    old = [dict(document_id="a", chunk_id="a-0", text="LegacyAlpha uses Redis for caching.")]
    new = [dict(document_id="a", chunk_id="a-0", text="CurrentBeta uses SQLite for persistence.")]

    def interrupt(method, path, **body):
        if path == "/documents/text":
            raise ConnectionError("injected")
        return api(method, path, **body)

    print(sync_light(api, old))
    unchanged = sync_light(api, old)
    assert not any(unchanged.values())
    try:
        sync_light(interrupt, new)
    except ConnectionError:
        assert not api("POST", "/documents/paginated", page=1)["pagination"]["total_count"]
    else:
        raise AssertionError("LightRAG interruption missing")
    print(sync_light(api, new))
    for query in ("LegacyAlpha", "CurrentBeta"):
        hits = api("POST", "/query/data", query=query, mode="naive", chunk_top_k=5)["data"]["chunks"]
        assert hits and all("LegacyAlpha" not in hit["content"] for hit in hits)
        assert new[0]["text"] in hits[0]["content"]
        assert _reference_to_hit(hits[0], 0, new)["entity"]["document_id"] == "a"
    print(sync_light(api, []))
    assert not api("POST", "/documents/paginated", page=1)["pagination"]["total_count"]


if __name__ == "__main__":
    with TemporaryDirectory() as temp, GraphDatabase.driver("bolt://127.0.0.1:17688", auth=None) as driver:
        with driver.session() as session:
            if session.run("MATCH (n) RETURN n LIMIT 1").single():
                raise RuntimeError("Neo4j test database must be empty")
            run(session, Path(temp))
    with requests.Session() as client:
        client.trust_env = False
        check_light(light_api(LightRAGHttpIndex("http://127.0.0.1:19621"), client))
