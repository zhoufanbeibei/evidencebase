"""Score saved answerable cases using Ragas in an isolated environment."""
import asyncio
import hashlib
import json
import math
import os
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import mean

from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import ContextRelevance, Faithfulness


async def main(run, chunks, output):
    load_dotenv()
    data = chunks.read_bytes()
    texts = {row["chunk_id"]: row["text"] for row in map(json.loads, data.splitlines())}
    probe = run.read_bytes()
    model = os.environ["QWEN_CHAT_MODEL"]
    rows = []
    async with AsyncOpenAI(api_key=os.environ["DASHSCOPE_API_KEY"],
                           base_url=os.environ["QWEN_BASE_URL"]) as client:
        llm = llm_factory(model, client=client, temperature=0, max_tokens=8192,
                          extra_body={'enable_thinking': False})
        faith = Faithfulness(llm=llm)
        relevance = ContextRelevance(llm=llm)
        for case in json.loads(probe)["cases"]:
            if not case["expected_source_ids"]:
                continue
            contexts = [texts[key] for key in case["retrieved_chunk_ids"]]
            args = dict(user_input=case["question"], retrieved_contexts=contexts)
            scores = {
                "context_relevance": (await relevance.ascore(**args)).value,
                "faithfulness": (await faith.ascore(response=case["answer"], **args)).value,
            }
            rows.append({"id": case["id"], "rule_coverage": case["answer_point_coverage"],
                         **{k: v if math.isfinite(v) else None for k, v in scores.items()}})
            print(rows[-1], flush=True)
    summary = {}
    for metric in ("rule_coverage", "context_relevance", "faithfulness"):
        values = [r[metric] for r in rows if r[metric] is not None]
        summary[metric] = {"valid": len(values), "mean": mean(values) if values else None}
    report = dict(ragas=version("ragas"), judge=model, cases=rows, summary=summary,
                  chunks_sha256=hashlib.sha256(data).hexdigest(),
                  answers_sha256=hashlib.sha256(probe).hexdigest())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False), "utf8")


if __name__ == "__main__":
    asyncio.run(main(*map(Path, sys.argv[1:])))
