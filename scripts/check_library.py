"""Run in a fresh app container with model credentials, without production volumes."""
import os
from tempfile import mkdtemp

from streamlit.testing.v1 import AppTest

from evidencebase.indexing.vector_index import MilvusVectorIndex
from evidencebase.ingestion.pipeline import load_chunks
from evidencebase.library import Library


def check(app):
    assert not app.exception and not app.error, [x.message[:160] for x in app.exception]


def click(app, label):
    check(app)
    button = next(x for x in app.button if x.label == label)
    assert not button.disabled
    button.click().run()
    check(app)
    print(label, "ok", flush=True)


def upload(app, text):
    app.file_uploader[0].clear().upload("notes.md", text.encode(), "text/markdown").run()
    check(app)


if __name__ == "__main__":
    os.chdir(mkdtemp())
    os.environ.pop("EVIDENCEBASE_LOG_DB", None)
    os.environ.pop("EVIDENCEBASE_API_URL", None)
    lib = Library("data/index/personal")
    app = AppTest.from_file("/app/src/evidencebase/ui.py", default_timeout=150).run()
    app.radio[0].set_value("资料管理").run()
    check(app)
    upload(app, "Orion stores project notes in SQLite.")
    click(app, "导入文档")
    assert lib.version() == 1
    click(app, "检查服务")
    click(app, "只读审计")
    upload(app, "Orion stores project notes in PostgreSQL.")
    assert next(x for x in app.button if x.label == "更新文档").disabled
    next(x for x in app.checkbox if x.label.startswith("覆盖")).check().run()
    click(app, "更新文档")
    assert lib.version() == 2
    app.radio[0].set_value("知识问答").run()
    app.radio[1].set_value("个人资料库").run()
    app.text_area[0].set_value("Which database stores Orion project notes?").run()
    click(app, "开始检索")
    assert any("PostgreSQL" in x.value for x in app.markdown)
    app.radio[0].set_value("资料管理").run()
    index = MilvusVectorIndex(lib.uri, "personal", 1024)
    index.delete_chunk_ids([load_chunks(lib.chunks)[0]["chunk_id"]])
    click(app, "只读审计")
    assert lib.history()[0]["status"] == "drift"
    next(x for x in app.checkbox if x.label.startswith("确认按")).check().run()
    click(app, "修复并复检")
    assert lib.history()[0]["status"] == "success"
    assert next(x for x in app.button if x.label == "删除文档").disabled
    next(x for x in app.checkbox if x.label.startswith("永久")).check().run()
    click(app, "删除文档")
    assert not lib.documents() and not list(lib.root.glob("*.md"))
    click(app, "只读审计")
    assert lib.history()[0]["status"] == "success"
    print("PASS", len(lib.history()))
