from __future__ import annotations

import json
import re
import time
from math import ceil
from pathlib import Path

from evidencebase.evaluation.ranking import canonical_sources
from evidencebase.evaluation.retrieval_eval import load_questions, validate_labels
from evidencebase.generation import QwenChatProvider
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query import answer_question_with_trace
from evidencebase.query import build_context
from evidencebase.query_rewriting import RewriteStrategy


_CITATION_PATTERN = re.compile(r"\[(?:chunk_id:\s*)?([A-Za-z0-9][A-Za-z0-9_-]*)\]")
_POINT_SPLIT_PATTERN = re.compile(r"\s*(?:/|、|或|或者|\bor\b)\s*", re.IGNORECASE)


def extract_citation_ids(answer: str) -> list[str]:
    answer = re.sub(r"`[^`\n]*`", "", answer)
    return list(dict.fromkeys(_CITATION_PATTERN.findall(answer)))


def resolve_citation_ids(answer: str, hits: list[dict]) -> list[str]:
    """Resolve numeric LightRAG references to the corresponding chunk IDs."""
    resolved = []
    hit_ids = [hit["entity"]["chunk_id"] for hit in hits]
    for citation_id in extract_citation_ids(answer):
        if citation_id.isdigit():
            index = int(citation_id) - 1
            if 0 <= index < len(hit_ids):
                citation_id = hit_ids[index]
        if citation_id not in resolved:
            resolved.append(citation_id)
    return resolved


def answer_point_coverage(answer: str, answer_points: list[str]) -> float:
    matched = fact_matches(answer, {"answer_points": answer_points})
    return sum(matched) / len(matched) if matched else 1.0


def fact_matches(answer, question):
    groups = question.get("facts")
    if groups is None:
        groups = [_POINT_SPLIT_PATTERN.split(p) for p in question.get("answer_points", [])]
    text = _normalize(answer)
    return [any(_normalize(t) in text for t in group if t.strip()) for group in groups]


class QwenAnswerJudge:
    def __init__(self, chat_provider: QwenChatProvider) -> None:
        self.chat_provider = chat_provider

    @classmethod
    def from_env(cls) -> "QwenAnswerJudge":
        return cls(QwenChatProvider.from_env())

    def score(
        self,
        question: str,
        answer: str,
        context: str,
        answer_points: list[str],
    ) -> dict:
        response = self.chat_provider.complete(
            system_prompt=(
                "你是 RAG 答案评估器。只能根据给定证据评估答案。"
                "请只输出 JSON，不要 Markdown。JSON 必须包含四个 1 到 5 的整数："
                "relevance、faithfulness、completeness、citation_accuracy，"
                "以及一个简短的 reason 字段。"
            ),
            user_prompt=(
                f"问题：{question}\n\n"
                f"答案要点：{json.dumps(answer_points, ensure_ascii=False)}\n\n"
                f"证据：\n{context}\n\n"
                f"答案：\n{answer}"
            ),
        )
        try:
            parsed = _parse_json_object(response)
            return _normalize_judge_result(parsed)
        except ValueError as error:
            return {"parse_error": str(error), "raw": response}


def evaluate_answers(
    questions_path: Path,
    chunks_path: Path,
    uri: Path,
    collection_name: str,
    strategy: str = "hybrid",
    graph_db: Path | None = None,
    rewrite_strategy: RewriteStrategy = "original",
    limit: int = 5,
    candidate_limit: int = 10,
    rrf_k: int = 60,
    with_judge: bool = False,
) -> dict:
    questions = load_questions(questions_path)
    chunks = load_chunks(chunks_path)
    mappings = validate_labels(questions, chunks)
    chunk_documents = {
        chunk["chunk_id"]: chunk["document_id"]
        for chunk in chunks
    }
    judge = QwenAnswerJudge.from_env() if with_judge else None
    cases = []
    answer_latencies = []

    for question in questions:
        started = time.perf_counter()
        answer, hits, queries = answer_question_with_trace(
            question=question["question"],
            uri=uri,
            collection_name=collection_name,
            limit=limit,
            strategy=strategy,
            chunks_path=chunks_path,
            graph_db=graph_db,
            rrf_k=rrf_k,
            candidate_limit=candidate_limit,
            rewrite_strategy=rewrite_strategy,
        )
        answer_latencies.append((time.perf_counter() - started) * 1000)

        retrieved_chunk_ids = [hit["entity"]["chunk_id"] for hit in hits]
        retrieved_documents = {
            hit["entity"]["document_id"]
            for hit in hits
        }
        expected_documents = set(question["expected_source_ids"])
        citation_ids = extract_citation_ids(answer)
        valid_citations = [
            citation_id
            for citation_id in citation_ids
            if citation_id in chunk_documents
        ]
        retrieved_citations = [
            citation_id
            for citation_id in citation_ids
            if citation_id in retrieved_chunk_ids
        ]
        cited_documents = {
            chunk_documents[citation_id]
            for citation_id in valid_citations
        }
        aliases = mappings[question["id"]]
        cited_documents = set(canonical_sources(cited_documents, aliases))
        matched = fact_matches(answer, question)
        case = {
            "id": question["id"],
            "question": question["question"],
            "answer": answer,
            "rewrite_queries": queries,
            "route": hits[0].get("route", strategy) if hits else None,
            "retrieved_chunk_ids": retrieved_chunk_ids,
            "expected_source_ids": sorted(expected_documents),
            "retrieved_source_hit": bool(retrieved_documents & expected_documents.union(aliases)),
            "fact_matches": matched,
            "answer_point_coverage": sum(matched) / len(matched) if matched else 1.0,
            "must_cite": bool(question.get("must_cite", False)),
            "citation_ids": citation_ids,
            "valid_citation_ids": valid_citations,
            "retrieved_citation_ids": retrieved_citations,
            "citation_present": bool(citation_ids),
            "citation_precision": _ratio(
                len(valid_citations),
                len(citation_ids),
            ),
            "citation_source_recall": _ratio(
                len(cited_documents & expected_documents),
                len(expected_documents),
            ),
        }
        if judge is not None and expected_documents:
            case["judge"] = judge.score(
                question=question["question"],
                answer=answer,
                context=build_context(hits),
                answer_points=[g[0] for g in question["facts"]] if "facts" in question else question.get("answer_points", []),
            )
        cases.append(case)

    report = {
        "question_count": len(questions),
        "strategy": strategy,
        "rewrite_strategy": rewrite_strategy,
        "limit": limit,
        "candidate_limit": candidate_limit,
        "rrf_k": rrf_k,
        "metrics": _aggregate_rule_metrics(cases),
        "latency_ms": {
            "answer_mean": sum(answer_latencies) / len(answer_latencies),
            "answer_p95": _p95(answer_latencies),
        },
        "cases": cases,
    }
    if with_judge:
        report["judge"] = _aggregate_judge_metrics([case for case in cases if "judge" in case])
    return report


def evaluate_backend_answers(
    questions_path: Path,
    chunks_path: Path,
    backends: dict[str, object],
    answer_provider: QwenChatProvider,
    planner: object,
    limit: int = 5,
) -> dict:
    """Compare answer quality for graph backends using the same labeled questions."""
    questions = load_questions(questions_path)
    chunks = load_chunks(chunks_path)
    mappings = validate_labels(questions, chunks)
    chunk_documents = {chunk["chunk_id"]: chunk["document_id"] for chunk in chunks}
    reports = {}
    for name, backend in backends.items():
        cases = []
        latencies = []
        for question in questions:
            started = time.perf_counter()
            if hasattr(backend, "query"):
                answer, hits = backend.query(question["question"], limit=limit)
            else:
                hits = backend.search(question["question"], planner=planner, limit=limit)
                answer = answer_provider.answer(question["question"], build_context(hits))
            latencies.append((time.perf_counter() - started) * 1000)
            citation_ids = resolve_citation_ids(answer, hits)
            valid_citations = [item for item in citation_ids if item in chunk_documents]
            retrieved_ids = [item["entity"]["chunk_id"] for item in hits]
            cited_documents = {chunk_documents[item] for item in valid_citations}
            expected = set(question["expected_source_ids"])
            aliases = mappings[question["id"]]
            cited_documents = set(canonical_sources(cited_documents, aliases))
            matched = fact_matches(answer, question)
            cases.append(
                {
                    "id": question["id"],
                    "answer": answer,
                    "expected_source_ids": sorted(expected),
                    "must_cite": bool(question.get("must_cite")),
                    "retrieved_chunk_ids": retrieved_ids,
                    "retrieved_source_hit": bool(
                        {item["entity"]["document_id"] for item in hits} & expected.union(aliases)
                    ),
                    "fact_matches": matched,
                    "answer_point_coverage": sum(matched) / len(matched) if matched else 1.0,
                    "citation_present": bool(citation_ids),
                    "citation_precision": _ratio(len(valid_citations), len(citation_ids)),
                    "citation_source_recall": _ratio(
                        len(cited_documents & expected), len(expected)
                    ),
                }
            )
        reports[name] = {
            "question_count": len(questions),
            "limit": limit,
            "metrics": _aggregate_rule_metrics(cases),
            "latency_ms": {
                "answer_mean": sum(latencies) / len(latencies) if latencies else 0.0,
                "answer_p95": _p95(latencies),
            },
            "cases": cases,
        }
    return {"question_count": len(questions), "backends": reports}


def summarize_answer_reports(report_paths: dict[str, Path]) -> dict:
    """Build one comparable summary from answer-level backend reports."""
    reports = {}
    counts = set()
    for name, path in report_paths.items():
        report = json.loads(path.read_text(encoding="utf-8"))
        counts.add(report["question_count"])
        metrics = report["backends"][name]
        if metrics["metrics"]["answer_point_coverage_mean"] is None:
            raise ValueError("Backend comparison requires answerable questions")
        reports[name] = {
            "question_count": report["question_count"],
            "answer_point_coverage_mean": metrics["metrics"]["answer_point_coverage_mean"],
            "citation_precision_mean": metrics["metrics"]["citation_precision_mean"],
            "citation_source_recall_mean": metrics["metrics"]["citation_source_recall_mean"],
            "answer_mean_ms": metrics["latency_ms"]["answer_mean"],
            "answer_p95_ms": metrics["latency_ms"]["answer_p95"],
            "source_report": str(path),
        }
    if len(counts) > 1:
        raise ValueError("answer reports must use the same question count")
    best_coverage = max(
        (item["answer_point_coverage_mean"] for item in reports.values()), default=0.0
    )
    for item in reports.values():
        item["coverage_gap_to_best"] = best_coverage - item["answer_point_coverage_mean"]
    return {
        "question_count": next(iter(counts), 0),
        "backends": reports,
        "best_answer_coverage_backend": max(
            reports,
            key=lambda name: reports[name]["answer_point_coverage_mean"],
            default=None,
        ),
    }


def _normalize(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


def _normalize_judge_result(result: dict) -> dict:
    normalized = {}
    for key in ("relevance", "faithfulness", "completeness", "citation_accuracy"):
        value = result.get(key)
        if not isinstance(value, int) or not 1 <= value <= 5:
            raise ValueError(f"judge field {key} must be an integer from 1 to 5")
        normalized[key] = value
    normalized["reason"] = str(result.get("reason", ""))
    return normalized


def _parse_json_object(response: str) -> dict:
    stripped = response.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if match is None:
            raise ValueError("judge response does not contain a JSON object")
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("judge response must be a JSON object")
    return parsed


def refusal_metrics(cases):
    negatives = [case for case in cases if not case["expected_source_ids"]]
    positives = [case for case in cases if case["expected_source_ids"]]
    for case in cases:
        case["refusal_detected"] = bool(re.search(
            r"知识库中没有(?:关于|与)|没有足够的?证据|证据不足|无法(?:确定|确认|回答|得知|判断|提供)|没有提供|未提供|未包含|未提及",
            case["answer"][:120],
        ))
        if not case["expected_source_ids"]:
            case["answer_point_coverage"] = None
    return {
        "unanswerable_count": len(negatives),
        "answerable_count": len(positives),
        "refusal_rate": sum(c["refusal_detected"] for c in negatives) / len(negatives) if negatives else None,
        "false_refusal_rate": sum(c["refusal_detected"] for c in positives) / len(positives) if positives else None,
    }


def _aggregate_rule_metrics(cases: list[dict]) -> dict:
    refusal = refusal_metrics(cases)
    cases = [case for case in cases if case["expected_source_ids"]]
    count = len(cases)
    required_citation_cases = [case for case in cases if case["must_cite"]]
    return {
        "refusal": refusal,
        "retrieved_source_recall": _ratio(
            sum(case["retrieved_source_hit"] for case in cases),
            count,
        ),
        "answer_point_coverage_mean": sum(
            case["answer_point_coverage"] for case in cases
        ) / count if count else None,
        "citation_presence": _ratio(
            sum(case["citation_present"] for case in required_citation_cases),
            len(required_citation_cases),
        ),
        "citation_precision_mean": sum(
            case["citation_precision"] for case in cases
        ) / count if count else None,
        "citation_source_recall_mean": sum(
            case["citation_source_recall"] for case in cases
        ) / count if count else None,
    }


def _aggregate_judge_metrics(cases: list[dict]) -> dict:
    valid_cases = [
        case["judge"]
        for case in cases
        if "judge" in case and "parse_error" not in case["judge"]
    ]
    result = {"valid_count": len(valid_cases), "parse_error_count": len(cases) - len(valid_cases)}
    if not valid_cases:
        return result
    for key in ("relevance", "faithfulness", "completeness", "citation_accuracy"):
        result[f"{key}_mean"] = sum(item[key] for item in valid_cases) / len(valid_cases)
    return result


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _p95(values: list[float]) -> float:
    return sorted(values)[max(0, ceil(len(values) * 0.95) - 1)]
