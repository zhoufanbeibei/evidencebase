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


def test_compose_ask_uses_api_without_local_index(tmp_path, monkeypatch):
    import requests
    from streamlit.testing.v1 import AppTest

    calls = []

    def post(url, json, timeout):
        calls.append((url, json))
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"answer":"from API","hits":[],"retrieval_queries":["RAG"]}'
        return response

    monkeypatch.setenv("EVIDENCEBASE_API_URL", "http://api:8001")
    monkeypatch.setenv("EVIDENCEBASE_LOG_DB", str(tmp_path / "requests.db"))
    monkeypatch.setattr(requests, "post", post)
    app = AppTest.from_file(str(Path("src/evidencebase/ui.py").resolve())).run(timeout=20)
    app.text_area[0].set_value("RAG").run()
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert any(item.value == "from API" for item in app.markdown)
    assert calls[0][0] == "http://api:8001/ask"
    assert calls[0][1]["chunks"] == "data/chunks/initial.jsonl"
    assert calls[0][1]["strategy"] == "hybrid"
