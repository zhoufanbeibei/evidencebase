"""Compare saved Phase 31 runs without calling model APIs."""
import json
from pathlib import Path

from evidencebase.evaluation.ranking import summarize


def compare(runs):
    base = runs[0]
    output = {}
    for run in runs:
        for key in ("config", "top_k", "rrf_k"):
            if run[key] != base[key]:
                raise ValueError(f"Mismatch: {key}")
        for key in ("model", "candidate_limit"):
            if run["rerank"][key] != base["rerank"][key]:
                raise ValueError(f"Mismatch: {key}")
        changes = {"gain": [], "loss": []}
        dual = []
        anchors = []
        for old, new in zip(base["cases"], run["cases"], strict=True):
            if old["id"] != new["id"]:
                raise ValueError("Different question order")
            delta = new["rerank_scores"]["recall_at_k"] - old["rerank_scores"]["recall_at_k"]
            if delta:
                changes["gain" if delta > 0 else "loss"].append(new["id"])
            if len(new["expected_source_ids"]) == 2:
                dual.append(new["rerank_scores"]["all_sources"])
            else:
                anchors.append(new["rerank_scores"])
        output[run["rewrite"]["strategy"]] = {
            "split_count": sum(len(c["rewrite_queries"]) > 1 for c in run["cases"]),
            "dual_complete": sum(dual), "dual_count": len(dual),
            "single_source": summarize(anchors), "overall": run["rerank"]["source_metrics"],
            "usage": run["usage"], "rerank_mean_ms": run["latency_ms"]["rerank_mean"],
            "vs_original": changes,
        }
    return output


if __name__ == "__main__":
    directory = Path("experiments/ranking")
    files = ["engineering_v2", "phase31_auto", "phase31_decompose"]
    runs = [json.loads((directory / f"{name}.json").read_text("utf8")) for name in files]
    print(json.dumps(compare(runs), indent=2))
