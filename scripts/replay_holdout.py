"""Generate holdout answers from frozen positive ranks and live negative retrieval."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from evaluate_reviewed import CHUNKS, TEST
from evidencebase.evaluation.answer_eval import fact_matches, refusal_metrics
from evidencebase.evaluation.retrieval_eval import load_questions
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.query import answer_question_with_trace, generate_answer


def replay(uri, folder):
    policy = json.loads(Path("experiments/release/reviewed_freeze.json").read_text("utf8"))
    run = json.loads((folder / "test_adaptive.json").read_text("utf8"))
    for path, name, key in [(TEST, "test", "questions"), (CHUNKS, "chunks", "chunks")]:
        digest = sha256(path.read_bytes()).hexdigest()
        if digest != policy[name + "_sha256"] or digest != run["config"][key + "_sha256"]:
            raise ValueError(f"Snapshot mismatch: {path}")
    rows = load_questions(TEST)
    chunks = {c["chunk_id"]: c for c in load_chunks(CHUNKS)}
    ranks = {c["id"]: c["adaptive_chunks"] for c in run["cases"]}
    budget = policy["context_bytes"]
    output = folder / "holdout_answers.json"
    if output.exists() or not uri.exists():
        raise ValueError("Use a fresh output and an existing engineering index")

    def answer(q):
        trace = {}
        if q["expected_source_ids"]:
            ids = ranks[q["id"]]
            text = generate_answer(q["question"], [{"entity": chunks[k]} for k in ids], budget, trace)
        else:
            text, hits, _ = answer_question_with_trace(
                q["question"], uri, "evidencebase_chunks", strategy=policy["answers"],
                chunks_path=CHUNKS, context_bytes=budget, trace=trace,
            )
            ids = [h["entity"]["chunk_id"] for h in hits]
        return dict(id=q["id"], expected_source_ids=q["expected_source_ids"], answer=text,
                    retrieved=ids, usage=trace, matched=fact_matches(text, q))

    with ThreadPoolExecutor(5) as pool:
        jobs = {q["id"]: pool.submit(answer, q) for q in rows if q["expected_source_ids"]}
        cases = [jobs[q["id"]].result() if q["id"] in jobs else answer(q) for q in rows]
    result = dict(config=run["config"], budget=budget, refusal=refusal_metrics(cases), cases=cases)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    replay(Path(sys.argv[1]), Path(sys.argv[2]))