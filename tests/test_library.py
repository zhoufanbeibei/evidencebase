from unittest.mock import patch

import pytest

from evidencebase.library import Library


def test_library_guards(tmp_path):
    lib = Library(tmp_path)
    for name in ("../x.md", "a\\x.txt", "x.exe", "x:bad.md"):
        with pytest.raises(ValueError):
            lib.run("import", 0, name, b"hello")
    with pytest.raises(ValueError):
        lib.run("import", 0, "empty.txt", b"  ")
    with pytest.raises(ValueError):
        lib.run("repair", 0)
    assert not lib.documents()


def test_failed_import_retries_and_protects_snapshot(tmp_path):
    lib = Library(tmp_path)
    with patch("evidencebase.library.sync_index", side_effect=RuntimeError("private material")):
        with pytest.raises(RuntimeError):
            lib.run("import", 0, "notes.md", b"hello")
    assert lib.pending()
    assert "private material" not in str(lib.history())
    assert lib.history()[0]["status"] == "failed"
    with pytest.raises(ValueError):
        lib.run("delete", 0, "notes.md", confirmed=True)
    with patch("evidencebase.library.sync_index", return_value={"index_version": 1}):
        lib.run("sync", 0)
    assert not lib.pending()
    assert lib.documents()[0].title == "notes.md"
    with pytest.raises(ValueError):
        lib.run("delete", 0, "notes.md")
    with pytest.raises(ValueError):
        lib.run("import", 0, "notes.md", b"new")
    with pytest.raises(ValueError):
        lib.run("delete", 9, "notes.md", confirmed=True)
    assert lib.documents()[0].local_path.read_bytes() == b"hello"


def test_audit_drift_is_visible(tmp_path):
    lib = Library(tmp_path)
    with patch("evidencebase.library.audit", return_value={"ok": False}):
        assert not lib.run("audit", 0)["ok"]
    assert lib.history()[0]["status"] == "drift"
