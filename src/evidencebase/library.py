"""Single-process personal workspace, separate from evaluation corpora."""
import hashlib
import json
import os
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from time import perf_counter

import requests

from evidencebase.audit import audit
from evidencebase.external import light_api
from evidencebase.incremental import load_index_state, sync_index
from evidencebase.ingestion.manifest import load_manifest
from evidencebase.ingestion.readers import read_chunks
from evidencebase.lightrag import LightRAGHttpIndex
from evidencebase.schemas import DocumentRecord

LOCK = RLock()
FORMATS = ("md", "txt", "html", "pdf", "docx", "py")


class Library:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest = self.root / "sources.jsonl"
        self.stage = self.root / "next.jsonl"
        self.state = self.root / "state.json"
        self.chunks = self.root / "chunks.jsonl"
        self.uri = self.root / "vectors.db"
        self.graph = self.root / "graph.db"

    def documents(self):
        return load_manifest(self.manifest) if self.manifest.exists() else []

    def pending(self):
        return self.stage.exists() or self.state.with_suffix(".json.pending").exists()

    def version(self):
        return load_index_state(self.state).get("index_version", 0)

    def history(self):
        path = self.root / "tasks.json"
        return json.loads(path.read_text("utf8")) if path.exists() else []

    def _record(self, tasks):
        temp = self.root / "tasks.tmp"
        temp.write_text(json.dumps(tasks[:30], ensure_ascii=False), encoding="utf8")
        temp.replace(self.root / "tasks.json")

    def run(self, action, version, name="", content=b"", *, confirmed=False, targets=(), progress=None):
        with LOCK:
            if progress:
                progress("检查索引版本和未完成任务")
            if version != self.version():
                raise ValueError("资料版本已变化，请刷新。")
            if self.pending() and action != "sync":
                raise ValueError("请先恢复上次同步。")
            docs = {d.title: d for d in self.documents()}
            if (action in ("delete", "repair") or action == "import" and name in docs) and not confirmed:
                raise ValueError("请确认本次操作。")
            started = perf_counter()
            task = dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        action=action, status="running")
            tasks = [task, *self.history()]
            self._record(tasks)
            try:
                if action in ("audit", "repair"):
                    if progress:
                        progress("比对本地和所选副本，修复后重新读取" if action == "repair" else "读取并比对索引")
                    result = self._inspect(action == "repair", targets)
                else:
                    result = self._sync(action, docs, name, content, progress)
                task["status"] = "success" if result.get("ok", True) else "drift"
                task["version"] = self.version()
                return result
            except Exception as exc:
                task.update(status="failed", error=type(exc).__name__)
                raise
            finally:
                task["ms"] = round((perf_counter() - started) * 1000)
                self._record(tasks)

    def _sync(self, action, docs, name, content, progress):
        if action == "delete":
            if name not in docs:
                raise ValueError("文档不存在。")
            del docs[name]
        elif action == "import":
            suffix = Path(name).suffix.lower()
            if (not name or len(name.encode()) > 240 or any(c in name for c in "/\\:\x00")
                    or suffix[1:] not in FORMATS or not 0 < len(content) <= 10 * 1024**2):
                raise ValueError("文件名、格式或大小不符合要求。")
            digest = hashlib.sha256(content).hexdigest()
            path = self.root / (digest + suffix)
            if not path.exists():
                temp = self.root / "upload.tmp"
                temp.write_bytes(content)
                temp.replace(path)
            doc = DocumentRecord(document_id=hashlib.sha256(name.encode()).hexdigest()[:24],
                                 title=name, source_type="upload", source_url="local/" + name,
                                 license="private", version=digest[:12], content_hash=digest,
                                 retrieved_at=datetime.now(timezone.utc).isoformat(), language="auto",
                                 local_path=path)
            try:
                if not list(read_chunks(doc, 800, 120)):
                    raise ValueError("无法提取正文。")
            except Exception:
                if not any(d.local_path == path for d in docs.values()):
                    path.unlink(missing_ok=True)
                raise ValueError("无法解析文件，请检查编码或文字层。") from None
            docs[name] = doc
        elif action != "sync" or not (self.stage.exists() or self.manifest.exists()):
            raise ValueError("请先导入文档。")
        if not self.stage.exists():
            temp = self.root / "next.tmp"
            temp.write_text("".join(d.model_dump_json() + "\n" for d in docs.values()), encoding="utf8")
            temp.replace(self.stage)
        previous = {d.local_path for d in self.documents()}
        if progress:
            progress("清单已保存，正在同步向量、图谱和文本块")
        result = sync_index(self.stage, self.chunks, self.uri, "personal", self.state, graph_db=self.graph)
        if progress:
            progress("发布新清单并清理未引用文件")
        self.stage.replace(self.manifest)
        for path in previous - {d.local_path for d in self.documents()}:
            if path.resolve().parent == self.root and len(path.stem) == 64 and path.suffix[1:] in FORMATS:
                path.unlink(missing_ok=True)
        return result

    def _inspect(self, repair, targets):
        with ExitStack() as stack:
            neo = light = None
            if "neo4j" in targets and os.getenv("PERSONAL_NEO4J_URI"):
                from neo4j import GraphDatabase

                driver = stack.enter_context(GraphDatabase.driver(
                    os.environ["PERSONAL_NEO4J_URI"],
                    auth=(os.getenv("PERSONAL_NEO4J_USER", "neo4j"), os.environ["PERSONAL_NEO4J_PASSWORD"])))
                neo = stack.enter_context(driver.session())
            if "lightrag" in targets and os.getenv("PERSONAL_LIGHTRAG_URL"):
                index = LightRAGHttpIndex(os.environ["PERSONAL_LIGHTRAG_URL"], os.getenv("PERSONAL_LIGHTRAG_KEY"))
                light = light_api(index, stack.enter_context(requests.Session()))
            if bool(neo) != ("neo4j" in targets) or bool(light) != ("lightrag" in targets):
                raise ValueError("请配置个人库专用后端。")
            return audit(self.state, repair=repair, neo=neo, light=light, allow_empty=not self.documents())
