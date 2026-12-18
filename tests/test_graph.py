from pathlib import Path
import pytest

from evidencebase.graph import QwenGraphExtractor
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.graph import build_graph
from evidencebase.graph import entity_aliases
from evidencebase.graph import export_neo4j_cypher
from evidencebase.graph import Neo4jGraphIndex
from evidencebase.graph import import_neo4j_cypher
from evidencebase.graph import normalize_name
from evidencebase.evaluation.graph_eval import evaluate_graph_backends
from evidencebase.evaluation.graph_eval import summarize_backend_reports
from evidencebase.lightrag import LightRAGHttpIndex


class FakeChatProvider:
    def __init__(self, response: str) -> None:
        self.response = response

    def complete(self, system_prompt: str, user_prompt: str, **kwargs) -> str:
        return self.response


class FakePlanner:
    def __init__(self, entities: list[str]) -> None:
        self.entities = entities

    def extract_entities(self, question: str) -> list[str]:
        return self.entities


def _chunk(chunk_id: str, text: str, index: int) -> dict:
    return {
        "chunk_id": chunk_id,
        "document_id": "doc-1",
        "title": "Graph test",
        "source_url": "https://example.com/graph",
        "text": text,
        "chunk_index": index,
        "heading_path": ["Test"],
    }


def test_normalize_name_removes_spaces_and_case() -> None:
    assert normalize_name("  RAG System ") == "ragsystem"


def test_entity_aliases_include_acronym() -> None:
    assert entity_aliases("Retrieval Augmented Generation") == [
        "retrievalaugmentedgeneration",
        "rag",
    ]


def test_graph_extractor_parses_json_response() -> None:
    provider = FakeChatProvider(
        '{"entities":[{"name":"RAG","type":"method"}],'
        '"relations":[{"source":"RAG","target":"LLM",'
        '"type":"uses"}]}'
    )

    result = QwenGraphExtractor(provider).extract("RAG uses LLM")

    assert result["entities"] == [{"name": "RAG", "type": "method"}]
    assert result["relations"][0]["type"] == "uses"


def test_sqlite_graph_index_replaces_document_and_searches_mentions(tmp_path: Path) -> None:
    index = SQLiteGraphIndex(tmp_path / "graph.db", recreate=True)
    chunks = [
        _chunk("doc-1-0000", "RAG uses LLM for grounded answers.", 0),
        _chunk("doc-1-0001", "LLM generates grounded answers.", 1),
    ]
    extraction = {
        "entities": [
            {"name": "RAG", "type": "method"},
            {"name": "LLM", "type": "model"},
        ],
        "relations": [
            {"source": "RAG", "target": "LLM", "type": "uses"},
        ],
    }
    index.replace_document("doc-1", chunks, extraction)

    hits = index.search("How does RAG use LLM?", FakePlanner(["RAG"]))

    assert hits
    assert hits[0]["entity"]["chunk_id"] == "doc-1-0000"
    assert any(hit["entity"]["chunk_id"] == "doc-1-0001" for hit in hits)
    assert index.counts() == {
        "documents": 1,
        "chunks": 2,
        "entities": 2,
        "relations": 1,
    }
    index.close()


def test_build_graph_reuses_extraction_cache(tmp_path: Path, monkeypatch) -> None:
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text(
        '{"chunk_id":"doc-1-0000","document_id":"doc-1",'
        '"title":"Test","source_url":"https://example.com",'
        '"text":"RAG uses LLM.","chunk_index":0,"heading_path":[]}'
        + "\n",
        encoding="utf-8",
    )

    class FakeExtractor:
        calls = 0

        def extract(self, text: str) -> dict:
            FakeExtractor.calls += 1
            return {
                "entities": [
                    {"name": "RAG", "type": "method"},
                    {"name": "LLM", "type": "model"},
                ],
                "relations": [
                    {"source": "RAG", "target": "LLM", "type": "uses"}
                ],
            }

    monkeypatch.setattr(
        "evidencebase.graph.QwenGraphExtractor.from_env",
        lambda: FakeExtractor(),
    )
    graph_db = tmp_path / "graph.db"

    first = build_graph(chunks_path, graph_db, recreate=True)
    second = build_graph(chunks_path, graph_db, recreate=True)

    assert first["documents_extracted"] == 1
    assert first["documents_cached"] == 0
    assert second["documents_extracted"] == 0
    assert second["documents_cached"] == 1
    assert FakeExtractor.calls == 1


def test_export_neo4j_cypher_writes_graph_entities_and_relations(tmp_path: Path) -> None:
    graph_db = tmp_path / "graph.db"
    index = SQLiteGraphIndex(graph_db, recreate=True)
    index.replace_document(
        "doc-1",
        [_chunk("doc-1-0000", "RAG uses LLM.", 0)],
        {
            "entities": [
                {"name": "RAG", "type": "method"},
                {"name": "LLM", "type": "model"},
            ],
            "relations": [
                {"source": "RAG", "target": "LLM", "type": "uses"}
            ],
        },
    )
    index.close()

    output = tmp_path / "export.cypher"
    counts = export_neo4j_cypher(graph_db, output)
    content = output.read_text(encoding="utf-8")

    assert counts == {"entities": 2, "chunks": 1, "mentions": 2, "relations": 1}
    assert "CREATE CONSTRAINT" in content
    assert "MERGE (s)-[r:RELATED_TO" in content


def test_neo4j_graph_index_maps_driver_records() -> None:
    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def run(self, query, **parameters):
            self.query = query
            return [
                {
                    "chunk_id": "doc-1-0000",
                    "document_id": "doc-1",
                    "title": "Test",
                    "source_url": "https://example.com",
                    "text": "Evidence",
                    "chunk_index": 0,
                    "entities": ["RAG"],
                    "score": 2,
                }
            ]

    class Driver:
        def session(self, database):
            return Session()

        def close(self):
            pass

    hits = Neo4jGraphIndex(Driver()).search("RAG", FakePlanner(["RAG"]))

    assert hits[0]["entity"]["chunk_id"] == "doc-1-0000"
    assert hits[0]["graph_entities"] == ["RAG"]


def test_import_neo4j_cypher_skips_comments_and_executes_statements(tmp_path: Path) -> None:
    cypher_path = tmp_path / "graph.cypher"
    cypher_path.write_text(
        "// comment\n\nCREATE (:Entity {name: 'RAG'});\n"
        "MERGE (:Chunk {chunk_id: 'c1'});\n",
        encoding="utf-8",
    )

    class Result:
        def consume(self):
            return None

    class Session:
        def __init__(self):
            self.statements = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def run(self, statement):
            self.statements.append(statement)
            return Result()

    class Driver:
        def __init__(self):
            self.session_instance = Session()

        def session(self, database):
            return self.session_instance

        def close(self):
            pass

    driver = Driver()
    count = import_neo4j_cypher(cypher_path, Neo4jGraphIndex(driver))

    assert count == 2
    assert len(driver.session_instance.statements) == 2


def test_evaluate_graph_backends_compares_recall_and_agreement(
    tmp_path: Path, monkeypatch
) -> None:
    graph_db = tmp_path / "graph.db"
    index = SQLiteGraphIndex(graph_db, recreate=True)
    index.replace_document(
        "doc-1",
        [_chunk("doc-1-0000", "RAG uses LLM.", 0)],
        {"entities": [{"name": "RAG", "type": "method"}], "relations": []},
    )
    index.close()
    questions = tmp_path / "questions.jsonl"
    questions.write_text(
        '{"id":"q1","question":"What is RAG?",'
        '"expected_source_ids":["doc-1"]}\n',
        encoding="utf-8",
    )

    class FakeNeo4j:
        def search(self, question, planner, limit):
            return [{"entity": {"chunk_id": "doc-1-0000", "document_id": "doc-1"}}]

        def close(self):
            pass

    monkeypatch.setattr(
        "evidencebase.evaluation.graph_eval.QwenGraphQueryPlanner.from_env",
        lambda: FakePlanner(["RAG"]),
    )
    report = evaluate_graph_backends(questions, graph_db, FakeNeo4j(), top_k=1)

    assert report["backends"]["sqlite"]["recall_at_k"] == 1.0
    assert report["backends"]["neo4j"]["recall_at_k"] == 1.0
    assert report["agreement"] == {"case_count": 1, "same_hit_count": 1}


def test_lightrag_http_index_maps_references(monkeypatch) -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return (
                b'{"references":[{"reference_id":"r1",'
                b'"file_path":"doc-1.md","content":["RAG evidence"]}]}'
            )

    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("evidencebase.lightrag.urlopen", fake_urlopen)
    hits = LightRAGHttpIndex("http://localhost:9621", "secret").search(
        "What is RAG?", limit=1
    )

    assert hits[0]["entity"]["document_id"] == "doc-1"
    assert hits[0]["entity"]["text"] == "RAG evidence"
    assert captured["request"].get_header("X-api-key") == "secret"


def test_lightrag_query_returns_answer_and_hits(monkeypatch) -> None:
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b'{"response":"answer","references":[]}'

    monkeypatch.setattr(
        "evidencebase.lightrag.urlopen", lambda *args, **kwargs: Response()
    )
    answer, hits = LightRAGHttpIndex("http://localhost:9621").query("RAG")
    assert answer == "answer"
    assert hits == []


def test_lightrag_http_index_matches_reference_content_to_document(
    monkeypatch, tmp_path: Path
) -> None:
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text(
        '{"chunk_id":"c1","document_id":"doc-1","title":"Test",'
        '"source_url":"source","text":"RAG evidence content",'
        '"chunk_index":0,"heading_path":[]}\n',
        encoding="utf-8",
    )

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return (
                b'{"references":[{"reference_id":"1",'
                b'"file_path":"1","content":["RAG evidence content"]}]}'
            )

    monkeypatch.setattr("evidencebase.lightrag.urlopen", lambda *args, **kwargs: Response())
    hits = LightRAGHttpIndex("http://localhost:9621", chunks_path=chunks_path).search(
        "RAG", limit=1
    )

    assert hits[0]["entity"]["document_id"] == "doc-1"
    assert hits[0]["entity"]["chunk_id"] == "c1"


def test_summarize_backend_reports_computes_best_and_ratios(tmp_path: Path) -> None:
    for name, recall, latency in (
        ("sqlite", 0.8, 100.0),
        ("neo4j", 0.7, 200.0),
        ("lightrag", 1.0, 50.0),
    ):
        (tmp_path / f"{name}.json").write_text(
            '{"question_count":30,"top_k":5,"backends":{"%s":'
            '{"hit_count":24,"recall_at_k":%s,"latency_mean_ms":%s,'
            '"latency_p95_ms":120,"cases":[]}}}' % (name, recall, latency),
            encoding="utf-8",
        )
    report = summarize_backend_reports(
        {name: tmp_path / f"{name}.json" for name in ("sqlite", "neo4j", "lightrag")}
    )

    assert report["best_recall_backend"] == "lightrag"
    assert report["fastest_backend"] == "lightrag"
    assert report["backends"]["neo4j"]["recall_gap_to_best"] == pytest.approx(0.3)
    assert report["backends"]["sqlite"]["latency_ratio_to_fastest"] == pytest.approx(2.0)
