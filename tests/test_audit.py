import json
from unittest.mock import MagicMock, Mock, patch

import pytest

from evidencebase.audit import audit, vector_diff
from evidencebase.external import sync_light, sync_neo
from evidencebase.lightrag import managed_documents


def test_vector_diff():
    expected = [{"chunk_id": key, "text": key} for key in "abc"]
    client = Mock()
    client.query.return_value = [expected[0], dict(expected[1], text="old"), {"chunk_id": "d"}]
    assert vector_diff(client, "test", expected) == {
        "missing": ["c"], "changed": ["b"], "extra": ["d"]}
    client.query.return_value = [expected[0]] * 16384
    with pytest.raises(ValueError, match="limit"):
        vector_diff(client, "test", expected)


def test_pending_blocks_repair(tmp_path):
    state = tmp_path / "state.json"
    state.write_text("{}")
    (tmp_path / "state.json.pending").touch()
    with pytest.raises(ValueError, match="pending"):
        audit(state, repair=True)


def test_light_audit_never_mutates():
    rows = [{"document_id": "x", "text": "hello"}]
    name = next(iter(managed_documents(rows)))
    api = Mock(side_effect=[
        {"configuration": {"enable_llm_cache": False}},
        {"documents": [{"file_path": name, "status": "failed"}],
         "pagination": {"has_next": False}},
    ])
    assert sync_light(api, rows, check=True) == {"missing": [], "extra": [], "failed": [name]}
    assert api.call_count == 2


def test_neo_audit_only_reads():
    tx = MagicMock()
    tx.run.return_value.single.return_value = None
    data = dict(entities=[], relations=[], mentions=[], chunks=[{"chunk_id": "a"}])
    assert sync_neo(tx, data, check=True)["chunks"] == 1
    assert all(call.args[0].startswith("MATCH") for call in tx.run.call_args_list)


def test_failed_recheck_stays_dirty(tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps(dict(state_version=1, index_version=2, documents={},
                                    chunks_path="chunks", graph_db="graph", uri=str(tmp_path),
                                    collection_name="test")), encoding="utf8")
    with patch("evidencebase.audit.snapshot", return_value={"chunks": []}), \
         patch("evidencebase.audit.open_milvus") as client, \
         patch("evidencebase.audit.MilvusVectorIndex") as index:
        client.return_value.query.return_value = [{"chunk_id": "orphan"}]
        report = audit(state, allow_empty=True)
        assert not report["ok"] and not report["writes"]
        index.assert_not_called()
        report = audit(state, repair=True, allow_empty=True)
        index.return_value.delete_chunk_ids.assert_called_once_with(["orphan"])
        assert not report["ok"] and report["after"]["milvus"]["extra"] == ["orphan"]
