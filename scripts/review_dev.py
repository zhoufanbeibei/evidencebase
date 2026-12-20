"""Export a local review sheet. Never replace an existing reviewer's work."""
import csv
import json
import sys
from pathlib import Path

from evidencebase.evaluation.retrieval_eval import load_questions, validate_labels
from evidencebase.ingestion.pipeline import load_chunks


def export(output):
    questions = load_questions(Path("data/eval/engineering_dev_v2.jsonl"))
    chunks = load_chunks(Path("data/chunks/engineering.jsonl"))
    validate_labels(questions, chunks)
    evidence = {c["chunk_id"]: c for c in chunks}
    audit = json.loads(Path("experiments/ranking/audit_v2.json").read_text("utf8"))
    misses = {c["id"]: c for c in audit["incomplete"]}
    priority = {"eng083", "eng093", "eng107"}
    questions.sort(key=lambda q: (q["id"] not in priority, q["id"] not in misses))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["编号", "审核结论", "建议修改", "题型", "问题", "要点", "候选缺失", "重排丢失", "证据原文"])
        for q in questions:
            miss = misses.get(q["id"], {})
            ids = list(q["evidence_chunk_ids"])
            for extra in q.get("alternatives", {}).values():
                ids.extend(extra)
            excerpts = [f"{k} {evidence[k]['source_url']}\n{evidence[k]['text']}" for k in ids]
            writer.writerow([q["id"], "待审", "", q["question_type"], q["question"],
                             json.dumps(q.get("facts", q["answer_points"]), ensure_ascii=False),
                             ", ".join(miss.get("absent_from_pool", [])),
                             ", ".join(miss.get("dropped_by_rerank", [])), "\n\n".join(excerpts)])


if __name__ == "__main__":
    export(Path(sys.argv[1]))
