"""Create an isolated, local-only English engineering corpus plus the original 12."""
import hashlib
import io
import json
from datetime import date
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from bootstrap_data import restore

sources = [
    ("datawhalechina/all-in-rag", "df20779771cedf72f74f2c2d83a8a706fe23a605", "docs/chapter"),
    ("fastapi/fastapi", "be154114d8e42cb8700f6da5e674581ee45acca0", "docs/en/docs/"),
    ("pydantic/pydantic", "779f9c03144d2732b0d7ec792b6a6507525ae098", "docs/"),
]
records = list(map(json.loads, Path("data/manifests/source_manifest.jsonl").read_text().splitlines()))
for record in records:
    restore(record)
seen = {record["content_hash"] for record in records}
for repo, version, prefix in sources:
    with urlopen(f"https://codeload.github.com/{repo}/zip/{version}", timeout=120) as response:
        archive = ZipFile(io.BytesIO(response.read()))
    name = repo.split("/")[1]
    for member in sorted(archive.namelist()):
        path = member.partition("/")[2]
        if not path.startswith(prefix) or not path.endswith(".md"):
            continue
        data = archive.read(member)
        if any(r["source_url"].endswith("/" + path) and repo in r["source_url"] for r in records):
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen or not 800 <= len(data) <= 80000:
            continue
        seen.add(digest)
        target = Path("data/raw/engineering") / name / f"{digest}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        records.append(dict(
            document_id=f"{name}-{hashlib.sha256(path.encode()).hexdigest()[:16]}",
            title=f"{name} / {path[len(prefix):]}", source_type="docs",
            source_url=f"https://github.com/{repo}/blob/{version}/{path}",
            license="CC BY-NC-SA 4.0" if name == "all-in-rag" else "MIT", version=version, retrieved_at=date.today().isoformat(),
            content_hash=digest, language="zh-CN" if name == "all-in-rag" else "en", local_path=target.as_posix(), tags=[name],
        ))
    print(name, len(records))
Path("data/manifests/engineering.jsonl").write_text(
    "".join(json.dumps(record) + "\n" for record in records), encoding="utf8"
)
