from pathlib import Path

import pytest

from evidencebase.evaluation.comparison import load_group, context_rows, read_report
from evidencebase.evaluation.ranking import summarize


@pytest.mark.parametrize("group,count,strategies", [("dev", 140, 10), ("legacy", 30, 4)])
def test_replay_reports(group, count, strategies):
    questions, runs, reports = load_group(group)
    assert len(questions) == count and len(runs) == strategies
    for run in runs.values():
        assert summarize(list(run["scores"].values())) == run["metrics"]
    if group == "dev":
        assert runs["Adaptive"]["metrics"]["mrr"] == 0.84
        assert reports["phase31_adaptive"]["rerank_calls"] == 44
        assert all(q["expected_source_ids"] for q in questions.values())


@pytest.mark.parametrize("field", ["config", "id", "chunk", "reranker", "candidate_limit"])
def test_incompatible_reports_rejected(monkeypatch, field):
    def changed(path):
        report = read_report(path)
        if path == "ranking/phase31_adaptive":
            if field == "config":
                report["config"]["chunks_sha256"] = "wrong"
            elif field in {"reranker", "candidate_limit"}:
                report[field] = "different"
            elif field == "id":
                report["cases"][1]["id"] = report["cases"][0]["id"]
            else:
                report["cases"][0]["adaptive_chunks"][0] = "unrelated-0000"
        return report

    monkeypatch.setattr("evidencebase.evaluation.comparison.read_report", changed)
    with pytest.raises(ValueError):
        load_group("dev")


def test_paired_context():
    cases = read_report("answer_eval/phase31_context")["cases"]
    rows = context_rows(cases)
    assert [r["input"] for r in rows] == [10388, 6523, 7977]
    assert [r["matched"] for r in rows] == [11, 10, 11]
    assert all(r["outside"] == 0 for r in rows)
    with pytest.raises(ValueError):
        context_rows(cases[:-1])


def test_panel_switch(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EVIDENCEBASE_LOG_DB", str(tmp_path / "log.db"))
    app = AppTest.from_file(str(Path("src/evidencebase/ui.py").resolve()), default_timeout=30).run()
    app.radio[0].set_value("实验对照").run()
    assert not app.exception and not app.error
    assert any("89.29%" == x.value for x in app.metric)
    for view in ["耗时与用量", "复现条件", "答案与引用", "拒答抽查", "检索对照"]:
        app.segmented_control[0].set_value(view).run()
        assert not app.exception and not app.error
    next(w for w in app.selectbox if w.label == "基线").select("original · Rerank").run()
    next(w for w in app.selectbox if w.label == "对照方案").select("decompose · Rerank").run()
    next(w for w in app.selectbox if w.label == "筛选对照方案").select("召回退步").run()
    assert next(w for w in app.selectbox if w.label == "逐题对照").value == "eng073"
    app.selectbox(key="eval_group").select("历史回归 · 30 题").run()
    assert not app.exception and not app.error
    assert any(x.value == "30" for x in app.metric)
    for label, count in [("审核开发集 v3 · 167 题", "167"), ("保留测试集 · 35 题", "35")]:
        app.selectbox(key="eval_group").select(label).run()
        assert not app.exception and not app.error
        assert any(x.label == "精确证据块对照" for x in app.expander)
        assert any(x.value == count for x in app.metric)
        app.segmented_control[0].set_value("耗时与用量").run()
        assert not app.exception and not app.error
        assert any(x.label == "Adaptive 重排次数" for x in app.metric)
        app.segmented_control[0].set_value("检索对照").run()
