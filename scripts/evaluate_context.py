"""Compare generation on identical saved adaptive retrieval results."""
import hashlib
import json
import sys
from pathlib import Path

from evidencebase.context import compact_context
from evidencebase.evaluation.answer_eval import QwenAnswerJudge, fact_matches
from evidencebase.query import build_context, generate_answer


def evaluate(output):
    run = json.loads(Path("experiments/ranking/phase31_adaptive.json").read_text("utf8"))
    data = {}
    for name, path, key in [("questions", "data/eval/engineering_dev_v2.jsonl", "id"),
                            ("chunks", "data/chunks/engineering.jsonl", "chunk_id")]:
        raw = Path(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != run["config"][name + "_sha256"]:
            raise ValueError(f"Snapshot mismatch: {path}")
        data[name] = {row[key]: row for row in map(json.loads, raw.splitlines())}
    judge = QwenAnswerJudge.from_env()
    cases = []
    output.parent.mkdir(parents=True, exist_ok=True)
    for case in run["cases"]:
        if case["id"] not in {"eng035", "eng051", "eng083", "eng093", "eng107", "eng139", "eng163"}:
            continue
        q = data["questions"][case["id"]]
        hits = [{"entity": data["chunks"][key]} for key in case["adaptive_chunks"]]
        for budget in (None, 3000, 4096):
            trace = {}
            answer = generate_answer(q["question"], hits, budget, trace)
            context = build_context(hits) if budget is None else compact_context(hits, budget)[0]
            points = [group[0] for group in q["facts"]] if "facts" in q else q["answer_points"]
            score = judge.score(q["question"], answer, context, points)
            cases.append(dict(id=q["id"], budget=budget, answer=answer, usage=trace,
                              matched=fact_matches(answer, q),
                              judge=score, judge_usage=judge.chat_provider.last_usage))
            output.write_text(json.dumps(dict(config=run["config"], cases=cases),
                                         ensure_ascii=False, indent=2), "utf8")
            print(q["id"], budget, trace["input_tokens"], score.get("citation_accuracy"), flush=True)


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]))
