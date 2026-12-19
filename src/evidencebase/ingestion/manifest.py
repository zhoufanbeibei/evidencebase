from __future__ import annotations

import json
from pathlib import Path

from evidencebase.schemas import DocumentRecord


def load_manifest(path: Path) -> list[DocumentRecord]:
    records: list[DocumentRecord] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                record["local_path"] = record["local_path"].replace("\\", "/")
                records.append(DocumentRecord.model_validate(record))
            except Exception as error:
                raise ValueError(f"Invalid manifest line {line_number}") from error
    return records
