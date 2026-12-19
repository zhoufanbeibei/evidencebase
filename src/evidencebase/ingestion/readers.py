import ast
from pathlib import Path

from evidencebase.ingestion.chunking import split_document


def sections(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        for number, page in enumerate(PdfReader(path).pages, 1):
            text = page.extract_text()
            if not text.strip():
                raise ValueError(f"{path} page {number}: no text layer, check OCR")
            yield f"page={number}", text
    elif suffix == ".docx":
        from docx import Document

        doc = Document(path)
        yield "", "\n".join(p.text for p in doc.paragraphs)
        for number, table in enumerate(doc.tables, 1):
            yield f"table={number}", "\n".join(
                " | ".join(c.text for c in row.cells) for row in table.rows
            )
    else:
        text = path.read_text(encoding="utf-8-sig")
        if suffix in {".htm", ".html"}:
            from bs4 import BeautifulSoup

            text = BeautifulSoup(text, "html.parser").get_text("\n", strip=True)
        if suffix == ".py":
            lines = text.splitlines(keepends=True)
            start = 0
            for node in ast.parse(text).body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    end = (node.decorator_list or [node])[0].lineno - 1
                    if end > start:
                        yield "", "".join(lines[start:end])
                    start = end
            text = "".join(lines[start:])
        yield "", text


def read_chunks(document, chunk_size, chunk_overlap):
    index = 0
    for anchor, text in sections(document.local_path):
        for chunk in split_document(document, text, chunk_size, chunk_overlap):
            chunk.chunk_index = index
            chunk.chunk_id = f"{document.document_id}-{index:04d}"
            if anchor:
                chunk.source_url = document.source_url.split("#")[0] + "#" + anchor
                chunk.heading_path.insert(0, anchor)
            yield chunk
            index += 1
