"""Replay eng007 from saved reports without an index or model call."""
import json
from pathlib import Path

from evidencebase.evaluation.ranking import evidence_scores, source_scores


def main():
    root = Path(__file__).resolve().parents[1]
    data = (root / "data/eval/engineering_test.jsonl").read_text("utf8")
    question = next(q for q in map(json.loads, data.splitlines()) if q["id"] == "eng007")
    report = root / "experiments/answer_eval/holdout_answers.json"
    cases = json.loads(report.read_text("utf8"))["cases"]
    case = next(c for c in cases if c["id"] == question["id"])
    chunks = case["retrieved"]
    sources = [chunk.rsplit("-", 1)[0] for chunk in chunks]

    print("eng007 离线回放", question["question"])
    for point, target in zip(question["answer_points"], question["evidence_chunk_ids"], strict=True):
        print(f"标注答案要点 {point} → {target}")

    print("\n排名  块 ID                           目标文档  标注块  送入模型  回答引用")
    usage = case["usage"]
    for i, chunk in enumerate(chunks, 1):
        flags = (
            sources[i - 1] in question["expected_source_ids"],
            chunk in question["evidence_chunk_ids"],
            chunk in usage["context_ids"],
            chunk in usage["cited_ids"],
        )
        print(f"{i:>3}   {chunk:<32}", "      ".join("是" if f else "否" for f in flags))

    print("\n只截取同一排名的前 K 条，不重新生成回答")
    print("K   至少命中一篇   来源召回   标注块召回")
    for k in range(1, len(chunks) + 1):
        docs = source_scores(sources, question["expected_source_ids"], k)
        blocks = evidence_scores(chunks, question, k)
        print(
            f"{k}        {docs['hit_at_k']}          {docs['recall_at_k']:>4.0%}"
            f"        {blocks['recall_at_k']:>4.0%}"
        )
    print("\n原始回答（仅对应完整排名）\n", case["answer"])


if __name__ == "__main__":
    main()
