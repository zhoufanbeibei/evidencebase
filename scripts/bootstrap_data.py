"""Restore only pinned public tutorial files. Run from the repository root."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen


def restore(record):
    path = Path(record["local_path"].replace("\\", "/"))
    root = Path("data/raw").resolve()
    prefix = "https://github.com/datawhalechina/all-in-rag/blob/"
    if not path.resolve().is_relative_to(root) or not record["source_url"].startswith(prefix):
        raise ValueError("Unexpected source or destination")
    if path.exists():
        data = path.read_bytes()
    else:
        url = record["source_url"].replace(prefix, "https://raw.githubusercontent.com/datawhalechina/all-in-rag/")
        with urlopen(url, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != record["content_hash"]:
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if hashlib.sha256(data).hexdigest() != record["content_hash"]:
        raise ValueError(f"SHA256 mismatch: {path}")
    if not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as output:
            output.write(data)
    print("verified", path)


if __name__ == "__main__":
    for line in Path("data/manifests/source_manifest.jsonl").read_text(encoding="utf8").splitlines():
        if line.strip():
            restore(json.loads(line))
