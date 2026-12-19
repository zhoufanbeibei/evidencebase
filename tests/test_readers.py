from docx import Document
from evidencebase.ingestion.readers import read_chunks, sections
from evidencebase.ingestion.manifest import load_manifest
from pathlib import Path


def test_html_code_and_word(tmp_path):
    html = tmp_path / "x.html"
    html.write_text("<script>bad()</script><p>good</p>")
    assert list(sections(html)) == [("", "good")]
    code = tmp_path / "x.py"
    code.write_text("x=1\n@staticmethod\ndef f(): pass")
    assert list(sections(code))[1][1].startswith("@")
    word = tmp_path / "x.docx"
    doc = Document()
    doc.add_paragraph("title")
    doc.add_table(1, 1).cell(0, 0).text = "fact"
    doc.save(word)
    assert list(sections(word)) == [("", "title"), ("table=1", "fact")]


def test_page_sources_and_unique_ids(monkeypatch):
    doc = load_manifest(Path("data/manifests/source_manifest.jsonl"))[0]
    monkeypatch.setattr("evidencebase.ingestion.readers.sections",
                        lambda path: [("page=1", "one"), ("page=2", "two")])
    first, second = read_chunks(doc, 800, 120)
    assert first.chunk_id != second.chunk_id
    assert second.source_url.endswith("#page=2")
