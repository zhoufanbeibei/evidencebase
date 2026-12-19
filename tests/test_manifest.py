from pathlib import Path

from evidencebase.ingestion.manifest import load_manifest


def test_load_manifest() -> None:
    manifest = Path("data/manifests/source_manifest.jsonl")

    records = load_manifest(manifest)

    assert len(records) == 12
    assert records[0].document_id == "rag-intro"
    assert records[0].local_path.name == "01_RAG_intro.md"

