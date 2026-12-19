import importlib.util
from pathlib import Path


def test_ui_module_is_importable() -> None:
    module_path = Path("src/evidencebase/ui.py")
    assert module_path.exists()
    assert importlib.util.spec_from_file_location("evidencebase.ui", module_path)


def test_workspaces(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EVIDENCEBASE_LOG_DB", str(tmp_path / "requests.db"))
    app = AppTest.from_file(str(Path("src/evidencebase/ui.py").resolve())).run(timeout=20)
    assert not app.exception
    for page in app.radio[0].options:
        app.radio[0].set_value(page).run(timeout=20)
        assert not app.exception and not app.error
