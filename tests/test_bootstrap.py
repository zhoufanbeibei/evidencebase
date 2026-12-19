import hashlib
import io
import runpy
import pytest


def test_bootstrap_pinned_bytes_and_local_edits(tmp_path, monkeypatch):
    restore = runpy.run_path("scripts/bootstrap_data.py")["restore"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(restore.__globals__, "urlopen", lambda *a, **kw: io.BytesIO(b"a\n"))
    record = dict(local_path="data/raw/x.md", source_url="https://github.com/datawhalechina/all-in-rag/blob/v/x.md",
                  content_hash=hashlib.sha256(b"a\r\n").hexdigest())
    restore(record)
    path = tmp_path / record["local_path"]
    assert path.read_bytes() == b"a\r\n"
    path.write_bytes(b"edited")
    with pytest.raises(ValueError, match="SHA256"):
        restore(record)
    assert path.read_bytes() == b"edited"
