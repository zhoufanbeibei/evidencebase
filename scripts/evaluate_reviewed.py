"""Run paired retrieval experiments on a dedicated engineering index."""
import json
import sys
from pathlib import Path

from check_release import sources
from evaluate_adaptive import evaluate
from evidencebase.evaluation.retrieval_eval import evaluate_retrieval, load_questions, validate_labels
from evidencebase.ingestion.pipeline import load_chunks

DEV = Path("data/eval/engineering_dev_v3.jsonl")
TEST = Path("data/eval/engineering_test.jsonl")
CHUNKS = Path("data/chunks/engineering.jsonl")


def check_splits():
    corpus = load_chunks(CHUNKS)
    if not sources(DEV).isdisjoint(sources(TEST)):
        raise ValueError("Shared source")
    rows = load_questions(DEV) + load_questions(TEST)
    if len({r["question"] for r in rows}) != len(rows):
        raise ValueError("Duplicate question")
    validate_labels(rows, corpus)


def run(split, uri, folder):
    questions = {"dev": DEV, "test": TEST}[split]
    if not uri.exists():
        raise FileNotFoundError(uri)
    check_splits()
    folder.mkdir(parents=True, exist_ok=True)
    for mode in ("original", "decompose", "adaptive"):
        output = folder / f"{split}_{mode}.json"
        if output.exists():
            raise FileExistsError(output)
        if mode == "adaptive":
            result = evaluate(uri, questions, folder / f"{split}_decompose.json")
        else:
            result = evaluate_retrieval(questions, CHUNKS, uri, "evidencebase_chunks",
                                        with_rerank=True, rewrite_strategy=mode)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))