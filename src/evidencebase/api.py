from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi import HTTPException
from pydantic import BaseModel
from pydantic import Field

from evidencebase.graph import QwenGraphQueryPlanner
from evidencebase.graph import SQLiteGraphIndex
from evidencebase.query import answer_question_with_trace
from evidencebase.request_log import RequestLogger


app = FastAPI(title="EvidenceBase API", version="0.1.0")
request_logger = RequestLogger.from_env()


class AskRequest(BaseModel):
    details: bool = False
    question: str = Field(min_length=1)
    document_id: str | None = None
    strategy: Literal["dense", "hybrid", "rerank", "graph", "adaptive"] = "hybrid"
    rewrite: Literal["original", "multi-query", "step-back", "auto", "decompose"] = "original"
    uri: Path = Path("data/evidencebase_milvus.db")
    chunks: Path = Path("data/chunks/initial.jsonl")
    graph_db: Path = Path("data/graph/evidencebase_graph.db")
    collection: str = "evidencebase_chunks"
    limit: int = Field(default=5, ge=1, le=20)
    expansion: Literal["none", "neighbor", "parent"] = "none"
    context_bytes: int | None = Field(default=None, gt=0)
    candidate_limit: int = Field(default=10, ge=1, le=50)
    rrf_k: int = Field(default=60, ge=1)


class GraphSearchRequest(BaseModel):
    question: str = Field(min_length=1)
    graph_db: Path = Path("data/graph/evidencebase_graph.db")
    limit: int = Field(default=5, ge=1, le=20)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "evidencebase"}


@app.get("/metrics")
def metrics() -> dict:
    return {"strategies": request_logger.summary()}


@app.post("/ask")
def ask(request: AskRequest) -> dict:
    started = time.perf_counter()
    trace = {}
    details = {} if request.details else None
    try:
        answer, hits, queries = answer_question_with_trace(
            expansion=request.expansion, context_bytes=request.context_bytes, trace=trace, details=details,
            question=request.question,
            document_id=request.document_id,
            uri=request.uri,
            collection_name=request.collection,
            limit=request.limit,
            strategy=request.strategy,
            chunks_path=request.chunks,
            graph_db=request.graph_db,
            rrf_k=request.rrf_k,
            candidate_limit=request.candidate_limit,
            rewrite_strategy=request.rewrite,
        )
    except ValueError as error:
        request_logger.record(
            request.question, request.strategy, request.rewrite,
            (time.perf_counter() - started) * 1000, 0, str(error),
        )
        raise HTTPException(status_code=400, detail=str(error)) from error
    request_logger.record(
        request.question, request.strategy, request.rewrite,
        (time.perf_counter() - started) * 1000, len(hits),
    )
    return {
        "question": request.question,
        "answer": answer,
        "generation": trace,
        **({"details": details} if request.details else {}),
        "retrieval_strategy": request.strategy,
        "route": details["route"] if details else (hits[0].get("route", request.strategy) if hits else None),
        "rewrite_strategy": request.rewrite,
        "retrieval_queries": queries,
        "citations": [hit["entity"]["chunk_id"] for hit in hits],
        "hits": hits,
    }


@app.post("/graph/search")
def graph_search(request: GraphSearchRequest) -> dict:
    try:
        index = SQLiteGraphIndex(request.graph_db)
        try:
            hits = index.search(
                request.question,
                planner=QwenGraphQueryPlanner.from_env(),
                limit=request.limit,
            )
        finally:
            index.close()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"question": request.question, "hits": hits}
