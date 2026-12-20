from __future__ import annotations

import json
import hashlib
import re
import sqlite3
from pathlib import Path

from evidencebase.generation import QwenChatProvider
from evidencebase.ingestion.pipeline import load_chunks


_TOKEN_PATTERN = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]+")


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", "", name).casefold().strip()


def fallback_entities(question: str) -> list[str]:
    return list(dict.fromkeys(_TOKEN_PATTERN.findall(question)))[:8]


def entity_aliases(name: str) -> list[str]:
    aliases = [normalize_name(name)]
    words = re.findall(r"[A-Za-z0-9]+", name)
    if len(words) > 1:
        aliases.append("".join(word[0] for word in words).casefold())
    return list(dict.fromkeys(alias for alias in aliases if alias))


class QwenGraphExtractor:
    def __init__(self, chat_provider: QwenChatProvider) -> None:
        self.chat_provider = chat_provider

    @classmethod
    def from_env(cls) -> "QwenGraphExtractor":
        return cls(QwenChatProvider.from_env())

    def extract(self, text: str) -> dict:
        response = self.chat_provider.complete(
            system_prompt=(
                "你是知识图谱抽取器。请从输入文本中抽取技术实体和实体关系。"
                "只输出 JSON，不要 Markdown。格式必须是 "
                '{"entities":[{"name":"实体名","type":"实体类型"}],'
                '"relations":[{"source":"实体名","target":"实体名",'
                '"type":"关系类型"}]}。'
                "实体名称要短，关系必须能被输入文本直接支持。"
            ),
            user_prompt=text,
            temperature=0.0,
        )
        parsed = _parse_json_object(response)
        entities = []
        seen_entities = set()
        for item in parsed.get("entities", []):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            name_norm = normalize_name(name)
            if not name_norm or name_norm in seen_entities:
                continue
            seen_entities.add(name_norm)
            entities.append(
                {
                    "name": name,
                    "type": str(item.get("type", "concept")).strip() or "concept",
                }
            )

        relations = []
        for item in parsed.get("relations", []):
            if not isinstance(item, dict):
                continue
            source = str(item.get("source", "")).strip()
            target = str(item.get("target", "")).strip()
            relation_type = str(item.get("type", "related_to")).strip()
            if source and target and relation_type:
                relations.append(
                    {
                        "source": source,
                        "target": target,
                        "type": relation_type,
                    }
                )
        return {"entities": entities, "relations": relations}


class QwenGraphQueryPlanner:
    def __init__(self, chat_provider: QwenChatProvider) -> None:
        self.chat_provider = chat_provider

    @classmethod
    def from_env(cls) -> "QwenGraphQueryPlanner":
        return cls(QwenChatProvider.from_env())

    def extract_entities(self, question: str) -> list[str]:
        response = self.chat_provider.complete(
            system_prompt=(
                "你是知识图谱查询规划器。请从用户问题中提取用于图谱检索的实体。"
                "只输出 JSON，格式为 {\"entities\":[\"实体名\"]}。"
            ),
            user_prompt=question,
            temperature=0.0,
        )
        try:
            parsed = _parse_json_object(response)
        except ValueError:
            return fallback_entities(question)
        entities = [
            str(entity).strip()
            for entity in parsed.get("entities", [])
            if str(entity).strip()
        ]
        return list(dict.fromkeys(entities + fallback_entities(question)))[:12]


class SQLiteGraphIndex:
    def __init__(self, path: Path, recreate: bool = False) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        if recreate:
            self._drop_tables()
        self._create_tables()

    def close(self) -> None:
        self.connection.close()

    def replace_document(
        self,
        document_id: str,
        chunks: list[dict],
        extraction: dict,
        commit: bool = True,
    ) -> None:
        connection = self.connection
        connection.execute("DELETE FROM mentions WHERE document_id = ?", (document_id,))
        connection.execute("DELETE FROM relations WHERE document_id = ?", (document_id,))
        connection.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        for chunk in chunks:
            connection.execute(
                """
                INSERT INTO chunks
                (chunk_id, document_id, title, source_url, text, chunk_index, heading_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk["chunk_id"],
                    chunk["document_id"],
                    chunk["title"],
                    chunk["source_url"],
                    chunk["text"],
                    chunk["chunk_index"],
                    " > ".join(chunk.get("heading_path", [])),
                ),
            )

        entity_ids = {}
        for entity in extraction.get("entities", []):
            name = entity["name"]
            name_norm = normalize_name(name)
            entity_id = f"{name_norm}::{entity['type']}"
            entity_ids[name_norm] = entity_id
            connection.execute(
                """
                INSERT INTO entities (entity_id, name, name_norm, entity_type)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(entity_id) DO UPDATE SET name=excluded.name
                """,
                (entity_id, name, name_norm, entity["type"]),
            )
            for alias_norm in entity_aliases(name):
                connection.execute(
                    """
                    INSERT OR IGNORE INTO entity_aliases (entity_id, alias_norm)
                    VALUES (?, ?)
                    """,
                    (entity_id, alias_norm),
                )
            mention_chunks = [
                chunk
                for chunk in chunks
                if name_norm in normalize_name(chunk["text"])
            ] or chunks[:1]
            for chunk in mention_chunks:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO mentions (entity_id, chunk_id, document_id)
                    VALUES (?, ?, ?)
                    """,
                    (entity_id, chunk["chunk_id"], document_id),
                )

        for relation in extraction.get("relations", []):
            source_id = entity_ids.get(normalize_name(relation["source"]))
            target_id = entity_ids.get(normalize_name(relation["target"]))
            if source_id is None or target_id is None:
                continue
            evidence_chunk = _find_evidence_chunk(
                chunks,
                relation["source"],
                relation["target"],
            )
            if evidence_chunk is None:
                continue
            connection.execute(
                """
                INSERT OR REPLACE INTO relations
                (source_entity_id, target_entity_id, relation_type, document_id, chunk_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    target_id,
                    relation["type"],
                    document_id,
                    evidence_chunk["chunk_id"],
                ),
            )
        connection.execute(
            """
            DELETE FROM entities
            WHERE NOT EXISTS (
                SELECT 1 FROM mentions WHERE mentions.entity_id = entities.entity_id
            )
            AND NOT EXISTS (
                SELECT 1 FROM relations
                WHERE relations.source_entity_id = entities.entity_id
                   OR relations.target_entity_id = entities.entity_id
            )
            """
        )
        connection.execute(
            """
            DELETE FROM entity_aliases
            WHERE NOT EXISTS (
                SELECT 1 FROM entities WHERE entities.entity_id = entity_aliases.entity_id
            )
            """
        )
        if commit:
            connection.commit()

    def search(
        self,
        question: str,
        planner: QwenGraphQueryPlanner,
        limit: int = 5,
    ) -> list[dict]:
        query_entities = planner.extract_entities(question)
        matched_entity_ids = self._match_entities(query_entities)
        scores: dict[str, float] = {}
        chunk_entities: dict[str, set[str]] = {}
        chunk_relations: dict[str, list[dict]] = {}
        for entity_id in matched_entity_ids:
            for row in self.connection.execute(
                """
                SELECT mentions.chunk_id, entities.name
                FROM mentions JOIN entities USING (entity_id)
                WHERE mentions.entity_id = ?
                """,
                (entity_id,),
            ):
                chunk_id, entity_name = row
                scores[chunk_id] = scores.get(chunk_id, 0.0) + 2.0
                chunk_entities.setdefault(chunk_id, set()).add(entity_name)
            for row in self.connection.execute(
                """
                SELECT relations.chunk_id,
                       relations.source_entity_id,
                       relations.target_entity_id,
                       relations.relation_type,
                       source.name,
                       target.name
                FROM relations
                JOIN entities AS source ON source.entity_id = relations.source_entity_id
                JOIN entities AS target ON target.entity_id = relations.target_entity_id
                WHERE relations.source_entity_id = ? OR relations.target_entity_id = ?
                """,
                (entity_id, entity_id),
            ):
                chunk_id, source_id, target_id, relation_type, source_name, target_name = row
                scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0
                chunk_entities.setdefault(chunk_id, set()).update(
                    (source_name, target_name)
                )
                chunk_relations.setdefault(chunk_id, []).append(
                    {
                        "source": source_name,
                        "target": target_name,
                        "type": relation_type,
                    }
                )
                neighbor_id = target_id if source_id == entity_id else source_id
                for mention in self.connection.execute(
                    """
                    SELECT mentions.chunk_id, entities.name
                    FROM mentions JOIN entities USING (entity_id)
                    WHERE mentions.entity_id = ?
                    """,
                    (neighbor_id,),
                ):
                    neighbor_chunk_id, neighbor_name = mention
                    scores[neighbor_chunk_id] = (
                        scores.get(neighbor_chunk_id, 0.0) + 0.75
                    )
                    chunk_entities.setdefault(neighbor_chunk_id, set()).add(
                        neighbor_name
                    )
                    chunk_relations.setdefault(neighbor_chunk_id, []).append(
                        {
                            "source": source_name,
                            "target": target_name,
                            "type": relation_type,
                        }
                    )
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
        results = []
        for chunk_id, score in ranked:
            row = self.connection.execute(
                """
                SELECT chunk_id, document_id, title, source_url, text, chunk_index, heading_path
                FROM chunks WHERE chunk_id = ?
                """,
                (chunk_id,),
            ).fetchone()
            if row is None:
                continue
            results.append(
                {
                    "chunk_id": row[0],
                    "score": score,
                    "graph_entities": sorted(chunk_entities.get(chunk_id, set())),
                    "graph_relations": chunk_relations.get(chunk_id, []),
                    "entity": {
                        "chunk_id": row[0],
                        "document_id": row[1],
                        "title": row[2],
                        "source_url": row[3],
                        "text": row[4],
                        "chunk_index": row[5],
                        "heading_path": row[6],
                    },
                }
            )
        return results

    def counts(self) -> dict[str, int]:
        return {
            "documents": self.connection.execute(
                "SELECT COUNT(DISTINCT document_id) FROM chunks"
            ).fetchone()[0],
            "chunks": self.connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
            "entities": self.connection.execute("SELECT COUNT(*) FROM entities").fetchone()[0],
            "relations": self.connection.execute("SELECT COUNT(*) FROM relations").fetchone()[0],
        }

    def _match_entities(self, names: list[str]) -> set[str]:
        matched = set()
        for name in names:
            aliases = entity_aliases(name)
            if not aliases:
                continue
            name_norm = aliases[0]
            rows = self.connection.execute(
                f"""
                SELECT DISTINCT entity_id FROM entity_aliases
                WHERE alias_norm IN ({','.join('?' for _ in aliases)})
                   OR alias_norm LIKE ?
                   OR ? LIKE '%' || alias_norm || '%'
                """,
                (*aliases, f"%{name_norm}%", name_norm),
            )
            matched.update(row[0] for row in rows)
        return matched


    def _drop_tables(self) -> None:
        for table in (
            "mentions",
            "relations",
            "entity_aliases",
            "entities",
            "chunks",
        ):
            self.connection.execute(f"DROP TABLE IF EXISTS {table}")
        self.connection.commit()

    def _create_tables(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                title TEXT NOT NULL,
                source_url TEXT NOT NULL,
                text TEXT NOT NULL,
                chunk_index INTEGER NOT NULL,
                heading_path TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS entities (
                entity_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                name_norm TEXT NOT NULL,
                entity_type TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS entity_aliases (
                entity_id TEXT NOT NULL,
                alias_norm TEXT NOT NULL,
                PRIMARY KEY (entity_id, alias_norm)
            );
            CREATE TABLE IF NOT EXISTS mentions (
                entity_id TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                document_id TEXT NOT NULL,
                PRIMARY KEY (entity_id, chunk_id)
            );
            CREATE TABLE IF NOT EXISTS relations (
                source_entity_id TEXT NOT NULL,
                target_entity_id TEXT NOT NULL,
                relation_type TEXT NOT NULL,
                document_id TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                PRIMARY KEY (
                    source_entity_id,
                    target_entity_id,
                    relation_type,
                    document_id,
                    chunk_id
                )
            );
            CREATE INDEX IF NOT EXISTS idx_mentions_entity ON mentions(entity_id);
            CREATE INDEX IF NOT EXISTS idx_entity_aliases_norm ON entity_aliases(alias_norm);
            CREATE INDEX IF NOT EXISTS idx_relations_source ON relations(source_entity_id);
            CREATE INDEX IF NOT EXISTS idx_relations_target ON relations(target_entity_id);
            """
        )
        self.connection.commit()


class Neo4jGraphIndex:
    def __init__(self, driver, database: str = "neo4j") -> None:
        self.driver = driver
        self.database = database

    @classmethod
    def from_env(cls) -> "Neo4jGraphIndex":
        import os
        from dotenv import load_dotenv

        load_dotenv()

        try:
            from neo4j import GraphDatabase
        except ImportError as error:
            raise ValueError(
                "Neo4j support requires the optional dependency: pip install -e .[graph]"
            ) from error
        uri = os.getenv("NEO4J_URI")
        user = os.getenv("NEO4J_USERNAME", "neo4j")
        password = os.getenv("NEO4J_PASSWORD")
        if not uri or not password:
            raise ValueError("NEO4J_URI and NEO4J_PASSWORD are required")
        return cls(
            GraphDatabase.driver(uri, auth=(user, password)),
            os.getenv("NEO4J_DATABASE", "neo4j"),
        )

    def close(self) -> None:
        self.driver.close()

    def search(
        self,
        question: str,
        planner: QwenGraphQueryPlanner,
        limit: int = 5,
    ) -> list[dict]:
        names = [normalize_name(name) for name in planner.extract_entities(question)]
        if not names:
            return []
        query = """
        MATCH (e:Entity)
        WHERE any(name IN $names WHERE
            e.name_norm = name OR e.name_norm CONTAINS name OR name CONTAINS e.name_norm
            OR any(alias IN coalesce(e.aliases, []) WHERE
                alias = name OR alias CONTAINS name OR name CONTAINS alias))
        OPTIONAL MATCH (e)-[:MENTIONS]->(direct:Chunk)
        OPTIONAL MATCH (e)-[:RELATED_TO*1..2]-(neighbor:Entity)-[:MENTIONS]->(related:Chunk)
        WITH e,
             collect(DISTINCT direct) AS direct_chunks,
             collect(DISTINCT related) AS related_chunks
        UNWIND (direct_chunks + related_chunks) AS c
        WITH c,
             collect(DISTINCT e.name) AS entities,
             count(DISTINCT CASE WHEN c IN direct_chunks THEN e.name END) * 3
             + count(DISTINCT CASE WHEN c IN related_chunks THEN e.name END) AS score
        RETURN c.chunk_id AS chunk_id, c.document_id AS document_id,
               c.title AS title, c.source_url AS source_url, c.text AS text,
               c.chunk_index AS chunk_index, entities, score
        ORDER BY score DESC, chunk_id
        LIMIT $limit
        """
        with self.driver.session(database=self.database) as session:
            records = session.run(query, names=names, limit=limit)
            return [
                {
                    "chunk_id": record["chunk_id"],
                    "score": record["score"],
                    "graph_entities": record["entities"],
                    "entity": {
                        "chunk_id": record["chunk_id"],
                        "document_id": record["document_id"],
                        "title": record["title"],
                        "source_url": record["source_url"],
                        "text": record["text"],
                        "chunk_index": record["chunk_index"],
                    },
                }
                for record in records
            ]


def import_neo4j_cypher(cypher_path: Path, index: Neo4jGraphIndex) -> int:
    """Execute one exported Neo4j statement per non-empty line."""
    statements = [
        line.strip()
        for line in cypher_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("//")
    ]
    with index.driver.session(database=index.database) as session:
        for statement in statements:
            session.run(statement).consume()
    return len(statements)


def build_graph(
    chunks_path: Path,
    graph_db: Path,
    recreate: bool = False,
    changed: set[str] | None = None,
) -> dict:
    chunks = load_chunks(chunks_path)
    grouped: dict[str, list[dict]] = {}
    for chunk in chunks:
        grouped.setdefault(chunk["document_id"], []).append(chunk)
    extractor = None
    usage = []
    prepared = {}
    extracted_documents = 0
    cached_documents = 0
    cache_path = graph_db.with_suffix(".extractions.json")
    extraction_cache = _load_extraction_cache(cache_path)
    for document_id, document_chunks in sorted(grouped.items()):
        text = "\n\n".join(chunk["text"] for chunk in document_chunks)
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cached = extraction_cache.get(document_id)
        if cached and cached.get("text_sha256") == text_hash:
            extraction = cached["extraction"]
            cached_documents += 1
        else:
            if extractor is None:
                extractor = QwenGraphExtractor.from_env()
            extraction = extractor.extract(text[:12000])
            extraction_cache[document_id] = {
                "text_sha256": text_hash,
                "extraction": extraction,
            }
            extracted_documents += 1
            if hasattr(extractor, "chat_provider"):
                usage.append(extractor.chat_provider.last_usage)
        prepared[document_id] = extraction
    index = SQLiteGraphIndex(graph_db, recreate=recreate)
    try:
        with index.connection:
            for doc, rows in grouped.items():
                if changed is None or doc in changed or recreate:
                    index.replace_document(doc, rows, prepared[doc], commit=False)
            previous = {row[0] for row in index.connection.execute("SELECT DISTINCT document_id FROM chunks")}
            for removed in previous - grouped.keys():
                index.replace_document(removed, [], {}, commit=False)
        counts = index.counts()
    finally:
        index.close()
    _save_extraction_cache(cache_path, {key: extraction_cache[key] for key in grouped})
    return {
        "extraction_usage": usage,
        "documents_extracted": extracted_documents,
        "documents_cached": cached_documents,
        **counts,
    }


def _find_evidence_chunk(
    chunks: list[dict],
    source: str,
    target: str,
) -> dict | None:
    source_norm = normalize_name(source)
    target_norm = normalize_name(target)
    for chunk in chunks:
        text_norm = normalize_name(chunk["text"])
        if source_norm in text_norm and target_norm in text_norm:
            return chunk
    return chunks[0] if chunks else None


def _parse_json_object(response: str) -> dict:
    stripped = response.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if match is None:
            raise ValueError("graph response does not contain a JSON object")
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("graph response must be a JSON object")
    return parsed


def _load_extraction_cache(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _save_extraction_cache(path: Path, cache: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def export_neo4j_cypher(graph_db: Path, output: Path) -> dict[str, int]:
    connection = sqlite3.connect(graph_db)
    lines = [
        "// EvidenceBase SQLite graph export",
        "CREATE CONSTRAINT evidencebase_entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.entity_id IS UNIQUE;",
        "CREATE CONSTRAINT evidencebase_chunk_id IF NOT EXISTS FOR (n:Chunk) REQUIRE n.chunk_id IS UNIQUE;",
    ]
    entity_count = 0
    chunk_count = 0
    relation_count = 0
    mention_count = 0
    for row in connection.execute(
        "SELECT entity_id, name, name_norm, entity_type FROM entities ORDER BY entity_id"
    ):
        entity_count += 1
        entity_id, name, name_norm, entity_type = row
        aliases = [item[0] for item in connection.execute(
            "SELECT alias_norm FROM entity_aliases WHERE entity_id = ? ORDER BY alias_norm",
            (entity_id,),
        )]
        lines.append(
            "MERGE (n:Entity {entity_id: %s}) SET n.name = %s, "
            "n.name_norm = %s, n.entity_type = %s, n.aliases = %s;"
            % (
                _cypher_string(entity_id),
                _cypher_string(name),
                _cypher_string(name_norm),
                _cypher_string(entity_type),
                "[" + ", ".join(_cypher_string(alias) for alias in aliases) + "]",
            )
        )
    for row in connection.execute(
        "SELECT chunk_id, document_id, title, source_url, text, chunk_index FROM chunks ORDER BY chunk_id"
    ):
        chunk_count += 1
        lines.append(
            "MERGE (n:Chunk {chunk_id: %s}) SET n.document_id = %s, "
            "n.title = %s, n.source_url = %s, n.text = %s, n.chunk_index = %s;"
            % tuple(_cypher_string(value) for value in row)
        )
    for row in connection.execute(
        "SELECT entity_id, chunk_id FROM mentions ORDER BY entity_id, chunk_id"
    ):
        mention_count += 1
        lines.append(
            "MATCH (e:Entity {entity_id: %s}), (c:Chunk {chunk_id: %s}) "
            "MERGE (e)-[:MENTIONS]->(c);" % tuple(_cypher_string(value) for value in row)
        )
    for row in connection.execute(
        "SELECT source_entity_id, target_entity_id, relation_type, document_id, chunk_id "
        "FROM relations ORDER BY source_entity_id, target_entity_id, chunk_id"
    ):
        relation_count += 1
        lines.append(
            "MATCH (s:Entity {entity_id: %s}), (t:Entity {entity_id: %s}) "
            "MERGE (s)-[r:RELATED_TO {relation_type: %s, document_id: %s, chunk_id: %s}]->(t);"
            % tuple(_cypher_string(value) for value in row)
        )
    connection.close()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "entities": entity_count,
        "chunks": chunk_count,
        "mentions": mention_count,
        "relations": relation_count,
    }


def _cypher_string(value: object) -> str:
    return json.dumps(str(value), ensure_ascii=False)
